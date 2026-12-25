# Giải thích code backend XómChat

Tài liệu này giải thích code trong `server/xomchat`: mỗi file làm gì, vì sao viết như vậy, và các phần nối với nhau ra sao. Định dạng chính xác của từng endpoint và frame nằm ở [PROTOCOL.md](PROTOCOL.md).

**Mục lục**

1. [Bức tranh chung](#1-bức-tranh-chung)
2. [Khởi động ứng dụng](#2-khởi-động-ứng-dụng)
3. [Cơ sở dữ liệu](#3-cơ-sở-dữ-liệu)
4. [Schema và lỗi](#4-schema-và-lỗi)
5. [Bảo mật và giới hạn tốc độ](#5-bảo-mật-và-giới-hạn-tốc-độ)
6. [Dependency của FastAPI](#6-dependency-của-fastapi)
7. [Tầng services](#7-tầng-services)
8. [Tầng REST API](#8-tầng-rest-api)
9. [Tầng thời gian thực](#9-tầng-thời-gian-thực)
10. [Ba luồng chạy từ đầu đến cuối](#10-ba-luồng-chạy-từ-đầu-đến-cuối)
11. [Kiểm thử](#11-kiểm-thử)
12. [Hạn chế cần biết](#12-hạn-chế-cần-biết)

## 1. Bức tranh chung

Backend dùng FastAPI, SQLAlchemy 2 (bất đồng bộ) và SQLite. Client nói chuyện với server theo hai đường:

- **REST** (`/api/...`) cho thao tác một lần: đăng ký, kết bạn, tạo nhóm, xem lịch sử.
- **WebSocket** (`/ws`) cho phần thời gian thực: gửi và nhận tin, "đang gõ", BUZZ, trạng thái online.

```
   HTTP /api/...                 WebSocket /ws
        │                              │
        ▼                              ▼
   api/*.py                  realtime/ws.py + handlers.py
        │                              │
        └──────────────┬───────────────┘
                       ▼
                 services/*.py  ───── emit ─────►  Notifier
                 (nghiệp vụ)                (realtime/manager.py)
                       │                               │
                       ▼                               ▼
              models.py + db.py               mọi tab của người nhận
                   (SQLite)
```

Tầng `services` không biết HTTP hay WebSocket. Nó nhận dữ liệu, kiểm tra quyền, ghi CSDL, rồi đẩy sự kiện qua một giao diện tên là `Notifier`. Nhờ vậy:

- Gửi tin bằng REST hay WebSocket đều gọi cùng một hàm `messages.send_message`, nên luật chỉ viết một lần.
- Khi test, ta thay `Notifier` thật bằng bản giả ghi lại sự kiện, không cần mở socket.

| File | Nhiệm vụ |
|---|---|
| `__main__.py` | Lệnh `python -m xomchat` |
| `main.py` | Lắp ghép ứng dụng FastAPI |
| `config.py` | Cấu hình từ biến môi trường |
| `db.py`, `models.py` | Kết nối CSDL và các bảng |
| `schemas.py`, `errors.py` | Dạng dữ liệu vào/ra và lỗi nghiệp vụ |
| `security.py`, `ratelimit.py` | Mật khẩu, token, chống spam |
| `deps.py` | Cấp phiên CSDL, người dùng hiện tại... cho endpoint |
| `services/` | Toàn bộ nghiệp vụ |
| `api/` | Các endpoint REST |
| `realtime/` | Endpoint WebSocket và sổ kết nối |

## 2. Khởi động ứng dụng

### 2.1. `__main__.py`: dòng lệnh

[Mã nguồn](../server/xomchat/__main__.py). Các bước trong `main()`:

1. Đọc tham số `--host`, `--port`, `--db`, `--static`, `--reload`, `--log-level`.
2. Nếu có `--static` mà thư mục đó thiếu `index.html` thì báo lỗi và dừng ngay.
3. `apply_options` ghi các tham số vào **biến môi trường**. Lý do: `--reload` chạy ứng dụng trong tiến trình con, và biến môi trường là thứ tiến trình con thừa hưởng được.
4. Thêm thư mục cha của package vào `sys.path` và `PYTHONPATH` để uvicorn import được `xomchat.main:app`.
5. Gọi `uvicorn.run(..., workers=1)`.

Chỉ chạy **một worker** vì danh sách kết nối và trạng thái online nằm trong bộ nhớ. Với hai tiến trình, người ở tiến trình này sẽ không nhận được tin phát từ tiến trình kia.

`ws_max_size` được đặt bằng giới hạn của ứng dụng cộng 1024 byte. Frame hơi quá cỡ vẫn lọt tới ứng dụng, nên client nhận được lỗi rõ ràng và giữ được kết nối. Frame quá cỡ hẳn thì uvicorn đóng kết nối với mã 1009.

### 2.2. `config.py`: cấu hình

[Mã nguồn](../server/xomchat/config.py). `Settings` là một dataclass có sẵn giá trị mặc định. `Settings.from_env()` đọc bốn biến môi trường:

| Biến | Ý nghĩa | Mặc định |
|---|---|---|
| `XOMCHAT_DB` | Đường dẫn file SQLite hoặc URL SQLAlchemy | `./xomchat.db` |
| `XOMCHAT_STATIC` | Thư mục web đã build | không phục vụ web |
| `XOMCHAT_CORS` | Các origin được phép, cách nhau dấu phẩy | `http://localhost:5173` |
| `XOMCHAT_TOKEN_TTL_DAYS` | Số ngày token còn hạn | 7 |

Các giới hạn còn lại (tốc độ gửi tin, thời gian chờ BUZZ, số lần đăng nhập sai) chỉ đổi được trong code, và test ghi đè chúng khi cần. `normalize_db_url` cho phép viết gọn `x.db` thay vì `sqlite+aiosqlite:///x.db`.

### 2.3. `main.py`: lắp ghép

[Mã nguồn](../server/xomchat/main.py). `create_app(settings)` làm lần lượt:

1. Bật logging và bộ lọc che token.
2. Tạo `FastAPI` kèm `lifespan`.
3. Gắn CORS, các hàm xử lý lỗi, router REST, router WebSocket và `/healthz`.
4. Gắn web tĩnh **sau cùng**, vì nó nhận mọi đường dẫn bắt đầu từ `/`. Gắn trước thì nó sẽ che mất API.

**Lifespan** là đoạn chạy lúc bật và tắt server:

```python
engine = create_engine(settings.db_url)
await init_db(engine)
manager = ConnectionManager()
...
app.state.ctx = make_context(settings, notifier=manager)
try:
    yield                              # server phục vụ ở đây
finally:
    await shutdown_websockets(app)     # đóng socket, chờ dọn dẹp
    await engine.dispose()             # rồi mới đóng CSDL
```

Nhờ đặt ở đây, `import xomchat.main` không mở CSDL. Khi tắt, thứ tự rất quan trọng: việc dọn dẹp WebSocket còn phải truy vấn CSDL để báo "offline", nên CSDL phải đóng cuối cùng. Server chờ tối đa 5 giây.

**Xử lý lỗi.** `register_error_handlers` đưa mọi lỗi về một dạng duy nhất `{"detail": {"code", "message"}}`:

| Lỗi | Xử lý |
|---|---|
| `AppError` (nghiệp vụ) | Dùng mã HTTP và thông điệp có sẵn trong lỗi |
| `RequestValidationError` | 422, bỏ trường `input` để không gửi trả mật khẩu người dùng vừa nhập |
| `StarletteHTTPException` | Dịch 404, 405... sang tiếng Việt |
| `Exception` bất kỳ | Ghi log đầy đủ, chỉ trả "Lỗi máy chủ" cho client |

**`SPAStaticFiles`.** Frontend React tự điều hướng nên một địa chỉ như `/chat/7` không ứng với file nào. Lớp này trả `index.html` cho các địa chỉ đó. Riêng đường dẫn thuộc `RESERVED_PREFIXES` (như `/api/sai-ten`) vẫn trả 404 đúng nghĩa.

## 3. Cơ sở dữ liệu

### 3.1. `db.py`: kết nối

[Mã nguồn](../server/xomchat/db.py).

- **PRAGMA khi mở kết nối.** `foreign_keys=ON` là bắt buộc vì SQLite mặc định không kiểm tra khoá ngoại, khi đó `ON DELETE CASCADE` không có tác dụng. `journal_mode=WAL` cho phép đọc trong lúc có người đang ghi.
- **`StaticPool` cho `:memory:`.** Mỗi kết nối tới `:memory:` là một CSDL riêng. Dùng chung một kết nối thì các phiên mới thấy cùng dữ liệu. Chỉ test dùng cách này.
- **`expire_on_commit=False`.** Mặc định, SQLAlchemy đánh dấu đối tượng là "cũ" sau commit và truy vấn lại khi ta đọc. Ở đây code thường commit xong mới dựng dữ liệu để phát, nên tắt đi.
- **`init_db`.** Tạo bảng còn thiếu, và thêm 6 phòng mặc định nếu chưa có phòng nào. Chạy lại nhiều lần vẫn an toàn.

### 3.2. `models.py`: các bảng

[Mã nguồn](../server/xomchat/models.py).

```
users ──< sessions                    (token đăng nhập)
users ──< buddies >── users           (quan hệ bạn bè)
users ──< members >── conversations   (ai ở hội thoại nào)
conversations ──< messages >── users  (người gửi)
```

| Bảng | Điểm đáng chú ý |
|---|---|
| `users` | `username` là duy nhất; mật khẩu lưu dạng `pw_hash` + `salt` |
| `sessions` | Khoá chính là chính token |
| `buddies` | Khoá chính là cặp `(user_id, buddy_id)` |
| `conversations` | Một bảng cho cả ba loại: `dm`, `group`, `room` |
| `members` | `last_read_id` ghi người này đã đọc tới tin nào |
| `messages` | `kind` là `text`, `system` hoặc `buzz` |

Các quyết định thiết kế:

- **Bạn bè lưu hai dòng.** Lời mời là một dòng `pending` từ người mời. Khi chấp nhận, có hai dòng `accepted`, mỗi chiều một dòng. Muốn lấy bạn của A chỉ cần lọc `user_id = A`.
- **`dm_key`** có dạng `"<id nhỏ>:<id lớn>"` và là duy nhất. An mở chat với Bình hay ngược lại đều ra cùng một khoá, nên CSDL đảm bảo mỗi cặp chỉ có một hội thoại riêng.
- **`last_read_id` thay cho cờ đã đọc từng tin.** Số tin chưa đọc là số tin có `id` lớn hơn mốc này. Mỗi thành viên chỉ tốn một số nguyên.
- **`sqlite_autoincrement`** khiến id tin không bao giờ bị dùng lại sau khi xoá. Phân trang và mốc đã đọc đều dựa vào điều này.
- **Chỉ mục `(conv_id, id)`** giúp lấy "50 tin mới nhất của hội thoại X" mà không phải quét cả bảng.
- **`UtcDateTime`.** SQLite không lưu múi giờ. Kiểu này đổi sang UTC khi ghi và gắn lại nhãn UTC khi đọc.

## 4. Schema và lỗi

### 4.1. `schemas.py`

[Mã nguồn](../server/xomchat/schemas.py). `models.py` mô tả dữ liệu trong CSDL, còn `schemas.py` mô tả dữ liệu đi qua mạng. Tách hai thứ này nên `pw_hash` không thể lọt ra ngoài: `UserOut` đơn giản là không có trường đó.

- **Lớp `...In`** kiểm tra dữ liệu client gửi lên (độ dài, mẫu ký tự). FastAPI tự trả 422 nếu sai.
- **Lớp `...Out`** là dữ liệu trả về.
- **`UserOut` và `MeOut`** khác nhau ở `status`. Chỉ `MeOut` (dữ liệu về chính mình) được có giá trị `invisible`.
- **`MAX_ID = 2**63 - 1`** là số nguyên lớn nhất SQLite lưu được. Chặn từ đầu thì số quá lớn thành lỗi 422, không thành lỗi 500.
- **`MessageIn`** từ chối tin toàn khoảng trắng nhưng không cắt khoảng trắng ở tin hợp lệ, để giữ thụt lề khi dán code.
- **`Ws...`** mô tả khung của frame WebSocket. Code chạy thật tự dựng dict trong `ws.py` và `common.py`, không dùng các lớp này.

### 4.2. `errors.py`

[Mã nguồn](../server/xomchat/errors.py). `AppError` có ba thông tin: `code` cho máy đọc, `message` tiếng Việt cho người đọc, và `http_status`. Các lớp con đặt sẵn mã: `BadRequest` 400, `Unauthorized` 401, `Forbidden` 403, `NotFound` 404, `Conflict` 409, `RateLimited` 429.

Service chỉ cần `raise Forbidden("...")`. REST đổi lỗi đó thành phản hồi HTTP, WebSocket đổi thành frame `error`.

## 5. Bảo mật và giới hạn tốc độ

### 5.1. `security.py`

[Mã nguồn](../server/xomchat/security.py).

- **Băm mật khẩu bằng scrypt.** Đây là hàm cố ý chậm và tốn khoảng 16 MiB RAM mỗi lần, nên dò hàng loạt rất đắt. Mỗi người có salt ngẫu nhiên 16 byte, vì thế hai người trùng mật khẩu vẫn có hash khác nhau.
- **`hmac.compare_digest`** so sánh trong thời gian không phụ thuộc vị trí byte sai. Dùng `==` có thể để lộ thông tin qua thời gian phản hồi.
- **`new_token`** sinh 32 byte ngẫu nhiên an toàn mật mã, thành chuỗi khoảng 43 ký tự.
- **`avatar_color`** lấy CRC32 của username chia dư cho số màu, nên cùng tên luôn ra cùng màu mà không cần chọn.

### 5.2. `ratelimit.py`

[Mã nguồn](../server/xomchat/ratelimit.py). Mọi lớp nhận tham số `clock`, nhờ đó test tua thời gian bằng đồng hồ giả thay vì phải chờ thật.

| Lớp | Cách hoạt động | Dùng cho |
|---|---|---|
| `TokenBucket` | Xô chứa 10 token, nạp 5 token/giây, mỗi tin tốn 1 | Gửi tin |
| `Cooldown` | Hai lần cách nhau ít nhất 10 giây | BUZZ |
| `AttemptLimiter` | Đếm lượt trong cửa sổ trượt | Nền cho `LoginGuard` |
| `LoginGuard` | 5 lần sai/5 phút cho mỗi cặp (IP, username), 30 lần cho mỗi IP | Đăng nhập |

`TokenBucket` không cần task nền để nạp. Mỗi lần gọi, nó tính số token được nạp từ khoảng thời gian đã trôi qua:

```python
self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
```

`LoginGuard` ghi lượt thử **trước khi** kiểm tra mật khẩu và hoàn lại nếu đúng. Nếu chỉ ghi sau khi biết sai, kẻ tấn công có thể gửi 100 yêu cầu cùng lúc và tất cả đều qua cửa trước khi lượt sai đầu tiên được ghi.

## 6. Dependency của FastAPI

[deps.py](../server/xomchat/deps.py) khai báo những thứ endpoint cần, FastAPI tự chuẩn bị trước khi gọi hàm:

| Tên | Cung cấp |
|---|---|
| `DbDep` | Một phiên CSDL riêng cho request, tự đóng khi xong |
| `CtxDep` | `ServiceContext` dùng chung |
| `UserDep` | Người dùng hiện tại, hoặc lỗi 401 |
| `AuthDep` | Người dùng kèm token (logout cần token) |
| `ManagerDep` | Sổ kết nối WebSocket |

Chuỗi xác thực: `parse_bearer` tách token khỏi header `Authorization: Bearer <token>`, `users.resolve_token` tra token trong CSDL, rồi trả về `User`. Endpoint chỉ cần có tham số `user: UserDep` là đã bắt buộc đăng nhập.

## 7. Tầng services

Mọi hàm theo cùng một khuôn: `async def fn(ctx, db, actor, ...)`, trong đó `actor` là người đang thao tác. Thứ tự làm việc cũng thống nhất:

> kiểm tra quyền → ghi CSDL → `commit` → phát sự kiện

Phát sau commit để không ai nhận thông báo về dữ liệu chưa được lưu.

### 7.1. `context.py`

[Mã nguồn](../server/xomchat/services/context.py). `ServiceContext` gom những thứ sống suốt thời gian server chạy: cấu hình, sổ hiện diện, notifier và các bộ giới hạn tốc độ. Phiên CSDL và người dùng thay đổi theo từng yêu cầu nên được truyền riêng.

### 7.2. `common.py`

[Mã nguồn](../server/xomchat/services/common.py). Các hàm dùng chung quan trọng:

- **`emit`** bỏ người nhận trùng rồi gọi notifier. Nếu gửi lỗi, nó chỉ ghi log, vì dữ liệu đã lưu xong và không nên báo thất bại cho người dùng.
- **`release`** kết thúc giao dịch để trả kết nối CSDL về pool trước khi phát. Gửi tới client chậm có thể mất vài giây, trong khi pool mặc định chỉ có tối đa 15 kết nối. Giữ kết nối trong lúc chờ gửi có thể làm cả server hết kết nối.
- **`require_member_ids`** vừa kiểm tra quyền vừa trả danh sách người nhận. Hội thoại không tồn tại cũng trả `Forbidden`, để người ngoài không dò được id nào có thật.
- **`store_message`** ghi tin và đẩy `last_read_id` của người gửi tới tin đó. Nó dùng `flush` để có `msg.id` ngay, còn `commit` do hàm gọi quyết định.

### 7.3. `users.py`: tài khoản

[Mã nguồn](../server/xomchat/services/users.py).

**`register`** kiểm tra trùng tên, băm mật khẩu, thêm user, rồi mở phiên đăng nhập luôn. Hai điểm cần chú ý:

- `asyncio.to_thread(hash_password, ...)` đưa scrypt sang luồng khác. Chạy thẳng thì mọi người dùng khác phải đứng chờ, vì server chỉ có một vòng lặp sự kiện.
- Vẫn phải bắt `IntegrityError` dù đã kiểm tra trước, vì hai người có thể đăng ký cùng tên đúng lúc đó. Ràng buộc UNIQUE của CSDL là chốt chặn cuối.

**`login`** trả cùng một thông điệp cho sai tên và sai mật khẩu, và đếm cả hai vào giới hạn đăng nhập sai.

**`resolve_token`** đổi token thành user. Token hết hạn bị xoá ngay lúc được dùng tới.

**`search`** tìm theo username hoặc tên hiển thị, tối đa 20 kết quả. `autoescape=True` để ký tự `%` và `_` được hiểu là chữ thường, không phải ký tự đại diện của SQL.

### 7.4. `buddies.py`: bạn bè

[Mã nguồn](../server/xomchat/services/buddies.py).

`request` xử lý các trường hợp:

| Tình huống | Kết quả |
|---|---|
| Tự mời mình | `BadRequest` |
| Đã là bạn hoặc đã mời | `Conflict` |
| Người kia đã mời mình | Thành bạn luôn |
| Còn lại | Lưu `pending`, người kia nhận `buddy.request` |

Trường hợp khó là hai người mời nhau **cùng lúc**: cả hai đều không thấy lời mời của người kia, và kết quả là hai lời mời treo. Code giải quyết như sau:

1. `_add_pending` ghi lời mời và `flush`. SQLite chỉ cho một bên ghi tại một thời điểm, nên lúc này phiên đang giữ khoá ghi.
2. `_is_pending` đọc lại CSDL. Bên ghi sau chắc chắn thấy lời mời của bên ghi trước.
3. Nếu thấy, gọi `_make_friends` để hai người thành bạn.

`_make_friends` tạo đủ hai dòng `accepted` rồi báo cho cả hai. Mỗi người nhận một bản khác nhau, vì "bạn" của An là Bình và ngược lại.

`decline` xoá lời mời và không báo cho người mời. `remove` xoá cả hai chiều bằng một câu lệnh, nên cũng dùng để thu hồi lời mời đã gửi.

### 7.5. `presence.py`: trạng thái online

[Mã nguồn](../server/xomchat/services/presence.py).

**`Notifier`** là một `Protocol`: lớp nào có hàm `send_to_users` là dùng được, không cần kế thừa. Đây là chỗ tách services khỏi WebSocket.

**`PresenceRegistry`** giữ hai thứ trong bộ nhớ: số kết nối và trạng thái tự chọn của mỗi người. Đếm kết nối là cần thiết vì một người có thể mở nhiều tab. `connect` trả `True` ở kết nối đầu tiên, `disconnect` trả `True` ở kết nối cuối cùng, và chỉ hai thời điểm đó mới cần báo cho bạn bè.

Có hai cách nhìn trạng thái:

- `own_status`: lựa chọn thật, có thể là `invisible`.
- `effective_status`: điều người khác thấy, trong đó `invisible` thành `offline`.

**`broadcast_presence`** lấy danh sách bạn trước rồi mới đọc trạng thái, ngay sát lúc gửi. Nếu đọc trạng thái trước, trong lúc chờ truy vấn người dùng có thể đã đổi trạng thái và bạn bè sẽ nhận giá trị cũ.

**`set_presence`** luôn báo cho bạn bè. Nếu thay đổi làm người đó hiện ra hoặc ẩn đi, nó báo thêm `room.presence` cho các phòng đã tham gia.

### 7.6. `conversations.py`: hội thoại

[Mã nguồn](../server/xomchat/services/conversations.py). File dài nhất, gồm năm phần.

**Dựng `ConversationOut`.** `build_outs` chỉ dùng 3 truy vấn (thành viên, tin cuối, số chưa đọc) cho bao nhiêu hội thoại cũng vậy. Cách viết ngây thơ là truy vấn riêng cho từng hội thoại, 50 hội thoại sẽ thành 150 truy vấn (lỗi N+1). Kết quả tính theo từng người xem, vì số chưa đọc khác nhau và tên của `dm` là tên người kia.

Số chưa đọc bỏ qua tin hệ thống và tin của chính mình. Điều kiện dùng `is_distinct_from` vì `sender_id` có thể là `NULL`, mà trong SQL so sánh `NULL != x` không cho kết quả đúng.

**Tin nhắn riêng.** `open_dm` yêu cầu hai người là bạn. Gọi nhiều lần vẫn ra một hội thoại. `_create_dm` ghi hội thoại và hai thành viên trong một savepoint, nên hoặc có đủ, hoặc không có gì. Nếu người kia vừa tạo trước, `dm_key` bị trùng và code trả về hội thoại đã có.

**Nhóm.**

- `create_group`: mọi thành viên phải là bạn của người tạo.
- `invite`: người mời phải ở trong nhóm, người được mời phải là bạn của người mời. Người mới được coi là đã đọc hết lịch sử, nên không bị báo hàng trăm tin chưa đọc.
- `leave_group`: chủ nhóm rời thì quyền chuyển cho người vào sớm nhất. Nhóm không còn ai thì bị xoá, tin nhắn xoá theo nhờ `CASCADE`.

**Phòng cộng đồng.** Ai cũng vào được. Hai điểm riêng:

- `_room_key` so tên phòng trong Python bằng `casefold` và chuẩn hoá Unicode NFC. Hàm `lower()` của SQLite chỉ hiểu chữ không dấu, sẽ coi "ĐÀ NẴNG" và "đà nẵng" là khác nhau.
- Khi có người vào phòng, chỉ người đó nhận `conv.update` (chứa cả danh sách thành viên). Người khác nhận `room.presence` nhỏ gọn. Nếu gửi danh sách N người cho cả N người, lượng dữ liệu tăng theo N².

**Danh sách.** `list_conversations` xếp theo tin mới nhất. Hội thoại chưa có tin thì dùng thời điểm tạo.

### 7.7. `messages.py`: tin nhắn

[Mã nguồn](../server/xomchat/services/messages.py).

```python
body = validate(MessageIn, text=text, client_msg_id=client_msg_id)
_check_rate(ctx, actor.id)
members = await require_member_ids(db, conv_id, actor)
out = await store_message(db, conv_id, actor, "text", body.text, body.client_msg_id)
await db.commit()
await emit(ctx, members, "msg.new", {"message": dump(out)})
```

- **`send_message`** phát cho mọi thành viên, **kể cả người gửi**, để các tab khác của họ cũng hiện tin.
- **`history`** phân trang bằng `before_id`, không dùng `OFFSET`. Tin mới đến giữa chừng không làm lệch trang. Truy vấn lấy từ mới về cũ rồi đảo lại, nên kết quả trả về theo thứ tự tăng dần.
- **`mark_read`** chỉ cho mốc tăng và không vượt quá tin mới nhất. Nếu client gửi số quá lớn mà ta chấp nhận, các tin đến sau sẽ bị coi là đã đọc.
- **`buzz`** chỉ dùng trong `dm`. Người kia nhận sự kiện `buzz` để rung cửa sổ, cả hai nhận `msg.new` để hiện trong lịch sử.
- **`typing`** chỉ phát, không lưu.

## 8. Tầng REST API

Thư mục [api/](../server/xomchat/api/). Mỗi endpoint rất mỏng: nhận dữ liệu, gọi service, trả kết quả.

```python
@router.post("/{conv_id}/messages", status_code=201)
async def send_message(
    conv_id: ConvId, body: MessageIn, user: UserDep, ctx: CtxDep, db: DbDep
) -> MessageOut:
    return await messages.send_message(
        ctx, db, user, conv_id, body.text, body.client_msg_id
    )
```

Kiểu của tham số làm phần lớn công việc: `ConvId` kiểm tra id, `MessageIn` kiểm tra body, `UserDep` bắt đăng nhập. Kiểu trả về cũng được FastAPI dùng để lọc dữ liệu và sinh tài liệu ở `/docs`.

| File | Đường dẫn | Nội dung |
|---|---|---|
| `auth.py` | `/api/auth` | Đăng ký, đăng nhập, đăng xuất |
| `users.py` | `/api/me`, `/api/users` | Hồ sơ, tìm người |
| `buddies.py` | `/api/buddies` | Bạn bè, lời mời |
| `conversations.py` | `/api/conversations` | Danh sách, dm, lịch sử, gửi tin, đã đọc |
| `groups.py` | `/api/groups` | Tạo nhóm, mời, rời |
| `rooms.py` | `/api/rooms` | Liệt kê, tạo, vào, rời phòng |

`logout` là endpoint duy nhất làm hai việc: xoá phiên trong CSDL, rồi đóng các WebSocket mở bằng token đó. Thiếu bước hai, tab đang mở vẫn nhận tin sau khi đăng xuất.

## 9. Tầng thời gian thực

### 9.1. `manager.py`: sổ kết nối

[Mã nguồn](../server/xomchat/realtime/manager.py). `ConnectionManager` là bản thật của `Notifier`. Nó nhớ mỗi người có những socket nào, mỗi socket mở bằng token nào, và một khoá cho mỗi socket.

**Gửi tới nhiều người** (`send_to_users`): chuyển frame thành JSON một lần, rồi gửi song song tới mọi socket bằng `asyncio.gather`.

**Gửi tới một socket** (`send_text`) có ba lớp bảo vệ:

1. Khoá `asyncio.Lock` để hai coroutine không cùng ghi vào một socket.
2. Hạn chót 5 giây, để client bị treo không giữ người khác mãi.
3. Gửi lỗi hoặc quá hạn thì gỡ socket khỏi sổ và đóng nó.

**`close_token`** (khi đăng xuất) gỡ hết socket khỏi sổ trước lần `await` đầu tiên. Trong asyncio, code khác chỉ chen vào được ở chỗ `await`, nên không có khoảng hở để sự kiện mới lọt tới socket đã đăng xuất.

**`encode`** giữ nguyên tiếng Việt trong JSON cho gọn. Nếu chuỗi có ký tự Unicode hỏng (surrogate lẻ) thì chuyển sang dạng escape để không ném lỗi.

### 9.2. `ws.py`: vòng đời một kết nối

[Mã nguồn](../server/xomchat/realtime/ws.py). `_serve` chạy từ lúc client nối vào đến khi ngắt:

1. **Accept rồi mới xác thực.** Nếu từ chối trước khi accept, trình duyệt chỉ thấy lỗi bắt tay chung chung và không đọc được mã 4401 (token sai, đừng nối lại).
2. **Đặt trạng thái ban đầu.** Kết nối đầu tiên đặt lại thành `online`, hoặc `invisible` nếu có `?status=invisible`. Làm trước khi báo bạn bè nên người đăng nhập ẩn không bị lộ dù chỉ thoáng qua.
3. **Ghi vào sổ** và báo online nếu là kết nối đầu tiên.
4. **Xác thực lại lần nữa.** Người dùng có thể đăng xuất đúng lúc giữa bước 1 và 3. Khi đó `close_token` chưa thấy socket này trong sổ, nên phải kiểm tra lại.
5. **`_receive_loop`** nhận từng frame, xử lý và trả đúng một phản hồi.
6. **Dọn dẹp** trong `finally`: gỡ khỏi sổ, báo offline nếu là kết nối cuối.

**`dispatch`** xử lý một frame: tách JSON, tìm hàm trong bảng `HANDLERS`, mở phiên CSDL mới, gọi hàm, trả `ack`. Lỗi nghiệp vụ thành frame `error`. Lỗi bất ngờ được ghi log và trả mã `internal`. Cả hai đều không làm đứt kết nối.

**`_spawn_tracked`** chạy việc báo offline trong một task riêng, vì hàm xử lý kết nối có thể bị huỷ giữa chừng. Task được ghi vào `ws_tasks` để `lifespan` chờ xong trước khi đóng CSDL. Do task chạy trễ hơn sự kiện, `_notify` kiểm tra lại người đó còn offline thật không. Nhờ vậy, tải lại trang nhanh không làm bạn bè thấy offline sai.

### 9.3. `handlers.py`: bảng lệnh

[Mã nguồn](../server/xomchat/realtime/handlers.py).

| Lệnh | Gọi tới | `ack.data` |
|---|---|---|
| `ping` | không gọi service | `{ts}` |
| `msg.send` | `messages.send_message` | `{message}` |
| `typing` | `messages.typing` | `{}` |
| `buzz` | `messages.buzz` | `{}` |
| `presence.set` | `presence.set_presence` | `{user}` |

Mỗi lệnh có một lớp Pydantic nhỏ để kiểm tra `data`. `StrictInt` bắt `conv_id` phải là số thật, chuỗi `"7"` bị từ chối. Thêm lệnh mới chỉ cần viết một hàm và thêm một dòng vào `HANDLERS`.

### 9.4. `logfilter.py`: che token

[Mã nguồn](../server/xomchat/realtime/logfilter.py). Trình duyệt không cho đặt header `Authorization` khi mở WebSocket, nên token phải nằm trong URL. Uvicorn lại ghi URL vào log. Bộ lọc này đổi `token=abc...` thành `token=***` trước khi log được in ra.

## 10. Ba luồng chạy từ đầu đến cuối

### 10.1. An gửi "Chào" cho Bình qua WebSocket

1. Tab của An gửi `{"type": "msg.send", "id": "r-1", "data": {"conv_id": 7, "text": "Chào", "client_msg_id": "c-1"}}`.
2. `_receive_loop` nhận frame, `dispatch` tìm ra `handle_msg_send`.
3. `messages.send_message` kiểm tra nội dung, tốc độ, quyền thành viên, rồi lưu tin và commit.
4. `emit` gọi `ConnectionManager.send_to_users`. Mọi tab của An và Bình nhận `msg.new`.
5. Tab đã gửi nhận thêm `{"type": "ack", "id": "r-1", ...}`.

Tab đã gửi thấy tin hai lần (`msg.new` và `ack`), nên client dùng `client_msg_id` hoặc `id` để gộp lại. Nếu Bình offline, bước 4 bỏ qua Bình. Khi quay lại, Bình thấy tin qua số chưa đọc và lịch sử.

### 10.2. Bình mở ứng dụng rồi đóng

1. Client nối `/ws?token=...`, server xác thực và ghi vào sổ.
2. `presence.connect` trả `True` (kết nối đầu tiên), nên bạn bè nhận `presence.update` với `online`, các phòng nhận `room.presence`.
3. Bình mở tab thứ hai. `connect` trả `False`, không ai được báo gì.
4. Bình đóng một tab. Vẫn còn kết nối nên vẫn online.
5. Bình đóng tab cuối. `disconnect` trả `True`, một task riêng báo `offline`.

### 10.3. An đăng xuất

1. `POST /api/auth/logout` xoá phiên trong bảng `sessions`.
2. `manager.close_token` gỡ và đóng mọi socket mở bằng token đó với mã 4401.
3. `_receive_loop` của các socket đó kết thúc, phần `finally` báo offline nếu An không còn kết nối nào.

Thiết bị khác của An dùng token khác nên không bị ảnh hưởng.

## 11. Kiểm thử

Chạy từ thư mục gốc:

```bash
.venv/bin/python -m pytest server/tests -q
```

| Nhóm | Cách test |
|---|---|
| `test_security`, `test_ratelimit`, `test_models` | Từng module nền, dùng đồng hồ giả |
| `test_services_*` | Gọi thẳng service với CSDL trong bộ nhớ và `FakeNotifier` |
| `test_api`, `test_ws` | Chạy cả ứng dụng qua `TestClient` với file SQLite tạm |
| `test_regress_*` | Giữ cho lỗi đã sửa không quay lại: mời kết bạn song song, trùng tên phòng, cạn pool, đăng xuất |

[fakes.py](../server/tests/fakes.py) chứa `FakeClock`, `FakeNotifier` và `Env`. [helpers.py](../server/tests/helpers.py) có các hàm đăng ký, kết bạn, mở dm dùng cho test API.

## 12. Hạn chế cần biết

- **Chỉ chạy một tiến trình.** Kết nối, trạng thái online và bộ đếm giới hạn nằm trong bộ nhớ, và mất khi khởi động lại. Muốn chạy nhiều tiến trình cần một kênh chung như Redis pub/sub.
- **Client chậm làm trễ người gửi.** `send_to_users` chờ mọi socket, nên một client treo có thể làm thao tác gửi chậm tới 5 giây trước khi bị gỡ.
- **Server không chống gửi trùng.** `client_msg_id` được lưu và trả lại nhưng không có ràng buộc duy nhất. Client gửi lại cùng một tin sẽ tạo ra hai tin.
- **Thêm thành viên và tin hệ thống không cùng một giao dịch.** Trong `join_room` và `invite`, savepoint của `_try_add_member` là lần ghi đầu tiên, và với driver SQLite đang dùng thì kết thúc savepoint đó đồng nghĩa với commit. Nếu server hỏng ngay sau đó, người dùng đã vào phòng nhưng thiếu dòng "X đã vào phòng".
- **Token lưu nguyên văn** trong bảng `sessions`. Ai đọc được file CSDL thì dùng được các phiên còn hạn. Có thể khắc phục bằng cách chỉ lưu hash của token.
- **`typing` và `presence.set` không bị giới hạn tốc độ**, chỉ tin nhắn và BUZZ có.
- **Đổi tên hiển thị không báo cho bạn bè.** `update_profile` chỉ phát sự kiện khi đổi câu trạng thái, nên bạn bè thấy tên mới sau khi tải lại danh sách.

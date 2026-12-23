# Giao thức XómChat

Tài liệu này là đặc tả chuẩn của giao thức giữa frontend (React) và backend (FastAPI) của XómChat. Giao thức gồm hai phần:

1. **REST** (tiền tố `/api`, JSON) cho các thao tác "một lần": đăng ký, đăng nhập, danh sách, tạo nhóm, lịch sử...
2. **WebSocket** (`/ws`, giao thức JSON tự thiết kế) cho phần thời gian thực: gửi/nhận tin, đang gõ, BUZZ, trạng thái hiện diện.

Mọi thay đổi xảy ra qua REST (kết bạn, tạo nhóm, gửi tin bằng REST...) cũng được server đẩy tới các client liên quan qua WebSocket, nên client chỉ cần lắng nghe một luồng sự kiện duy nhất.

## 1. Quy ước chung

- Mã hoá: JSON UTF-8. Thời gian là chuỗi ISO-8601 UTC, ví dụ `"2026-03-01T08:15:30Z"`.
- `username`: 3-20 ký tự, chỉ gồm `a-z`, `0-9`, `_` (mẫu `^[a-z0-9_]+$`).
- Xác thực: header `Authorization: Bearer <token>` cho mọi endpoint REST trừ `register`, `login`, `/healthz`. Token nhận được khi đăng ký/đăng nhập, hạn **7 ngày**.
- Máy chủ chạy 1 tiến trình (1 worker): trạng thái kết nối giữ trong bộ nhớ.

### 1.1. Định dạng lỗi REST

Mọi lỗi nghiệp vụ trả mã HTTP kèm body:

```json
{"detail": {"code": "conflict", "message": "Tên đăng nhập đã tồn tại."}}
```

| Mã HTTP | `code` | Ý nghĩa |
|---|---|---|
| 400 | `bad_request` | Dữ liệu không hợp lệ về nghiệp vụ |
| 401 | `unauthorized` | Thiếu/sai/hết hạn token, sai mật khẩu |
| 403 | `forbidden` | Không có quyền (không phải thành viên, không phải bạn...) |
| 404 | `not_found` | Không tìm thấy người dùng/hội thoại/phòng |
| 409 | `conflict` | Trùng dữ liệu (tên đăng nhập, đã là bạn...) |
| 422 | `bad_request` | Body/query sai mẫu (độ dài, kiểu dữ liệu). `detail` vẫn theo dạng chuẩn `{code, message}` và có thêm `errors` là danh sách lỗi chi tiết của Pydantic |
| 429 | `rate_limited` | Thao tác quá nhanh, hoặc đăng nhập sai quá nhiều lần |

ID hội thoại và tin nhắn (`{id}`, `conv_id`, `before_id`) phải nằm trong khoảng 1..2^63-1; ngoài khoảng này trả `422` (REST) hoặc frame `error` `bad_request` (WebSocket).

## 2. Kiểu dữ liệu

### 2.1. `User`

```json
{
  "username": "an",
  "display_name": "Nguyễn An",
  "status": "online",
  "status_msg": "Đang code Python",
  "avatar_color": "#2a9d8f"
}
```

- `status` thuộc `online` | `away` | `busy` | `offline`. Người dùng đặt `invisible` thì người khác thấy `offline`; chỉ chính họ thấy trạng thái thật của mình.
- `avatar_color`: màu hex, ổn định theo `username`.

### 2.1b. `MeOut` (thông tin của chính mình)

Giống `User` nhưng `status` thuộc `online` | `away` | `busy` | `invisible` | `offline`: **chính mình** thấy trạng thái thật đã chọn (kể cả `invisible`), còn người khác chỉ thấy `offline`. `MeOut` dùng ở `GET/PATCH /api/me`, trường `user` của `{token, user}` (register/login) và ack của `presence.set`.

- Khi chưa kết nối WebSocket (vừa đăng ký/đăng nhập), `status` là trạng thái đã đặt gần nhất của tài khoản trong bộ nhớ server, mặc định `online`.

### 2.2. `Buddy`

`User` cộng thêm `group_name` (mặc định `"Bạn bè"`):

```json
{
  "username": "binh", "display_name": "Trần Bình", "status": "away",
  "status_msg": "", "avatar_color": "#e76f51", "group_name": "Bạn bè"
}
```

### 2.3. `Message`

```json
{
  "id": 1042,
  "conv_id": 7,
  "sender": "an",
  "kind": "text",
  "text": "Chào Bình :)",
  "created_at": "2026-03-01T08:15:30Z",
  "client_msg_id": "c-91f2"
}
```

- `kind` thuộc `text` | `system` | `buzz`. Tin `system` (vào/rời nhóm, phòng) có `sender = null`.
- `id` tăng dần trong toàn hệ thống, dùng để phân trang (`before_id`) và đánh dấu đã đọc.
- `client_msg_id`: chuỗi do client sinh, để khớp tin tạm (optimistic) với tin thật và chống trùng.

### 2.4. `Conversation`

```json
{
  "id": 7,
  "kind": "dm",
  "name": "Trần Bình",
  "topic": "",
  "category": "",
  "members": ["an", "binh"],
  "last_message": { "...": "Message hoặc null" },
  "unread": 2
}
```

- `kind` thuộc `dm` (1-1) | `group` (nhóm riêng) | `room` (phòng cộng đồng).
- Với `dm`, `name` là `display_name` của người kia. `members` là danh sách `username`.
- `unread` = số tin có `id > last_read_id` của người xem.

### 2.5. `Room`

```json
{
  "id": 3,
  "name": "Lập trình Python",
  "topic": "Hỏi đáp, chia sẻ về Python",
  "category": "Công nghệ",
  "online_count": 4,
  "member_count": 17
}
```

Sáu phòng mặc định khi khởi tạo DB trống: "Quán cà phê Hà Nội" và "Sài Gòn đêm" (Địa phương), "Lập trình Python" (Công nghệ), "Góc âm nhạc" (Giải trí), "Ôn thi cao học" (Học tập), "Tán gẫu" (Chung).

## 3. REST API

### 3.1. Bảng endpoint

| Phương thức, đường dẫn | Body / query | Kết quả |
|---|---|---|
| `POST /api/auth/register` | `username` (3-20, `^[a-z0-9_]+$`), `password` (>= 6), `display_name` (1-40) | 201 `{token, user: MeOut}` |
| `POST /api/auth/login` | `username`, `password` | 200 `{token, user: MeOut}` |
| `POST /api/auth/logout` | - | 204, xoá phiên và đóng WebSocket mở bằng token đó (mã 4401) |
| `GET /api/me` | - | `MeOut` |
| `PATCH /api/me` | `display_name?`, `status_msg?` (<= 100) | `MeOut` |
| `GET /api/users?q=` | `q` >= 1 ký tự | `[User]` tối đa 20, không gồm chính mình |
| `GET /api/buddies` | - | `{buddies: [Buddy], incoming: [User], outgoing: [User]}` |
| `POST /api/buddies/requests` | `username` | 201; nếu người kia đã mời mình thì thành bạn luôn |
| `POST /api/buddies/requests/{username}/accept` | - | 200 |
| `POST /api/buddies/requests/{username}/decline` | - | 200 |
| `DELETE /api/buddies/{username}` | - | 204 |
| `GET /api/conversations` | - | `[Conversation]` (dm, group là thành viên, room đã tham gia), mới nhất lên đầu |
| `POST /api/conversations/dm` | `username` (phải là bạn) | `Conversation` (tạo nếu chưa có) |
| `GET /api/conversations/{id}/messages` | `before_id?`, `limit` <= 100 (mặc định 50) | `[Message]` tăng dần theo `id` |
| `POST /api/conversations/{id}/messages` | `text` 1-2000, `client_msg_id?` | 201 `Message` |
| `POST /api/conversations/{id}/read` | `last_id` | 204 |
| `POST /api/groups` | `name` 1-50, `members: [username]` (bạn bè) | 201 `Conversation` |
| `POST /api/groups/{id}/members` | `username` (phải là **bạn của người mời**) | 201 `Conversation` (chỉ thành viên mời được; chỉ áp dụng cho nhóm, không cho dm/phòng) |
| `DELETE /api/groups/{id}/members/me` | - | 204 |
| `GET /api/rooms` | `category?` | `[Room]` |
| `POST /api/rooms` | `name`, `topic`, `category` | 201 `Conversation` |
| `POST /api/rooms/{id}/join` | - | `{conversation, members: [User]}` |
| `POST /api/rooms/{id}/leave` | - | 204 |
| `GET /healthz` | - | `{"status": "ok"}` |

**Giới hạn đăng nhập sai:** trong cửa sổ 5 phút, tối đa 5 lần sai cho mỗi cặp (IP, username) và 30 lần sai cho mỗi IP (username không tồn tại cũng tính). Vượt giới hạn thì `POST /api/auth/login` trả `429` `rate_limited`, kể cả khi mật khẩu đúng, cho tới khi các lần sai cũ ra khỏi cửa sổ. Đăng nhập đúng xoá bộ đếm của cặp đó. Bộ đếm nằm trong bộ nhớ, mất khi server khởi động lại.

Tên phòng không được trùng, so sánh không phân biệt hoa thường, kể cả chữ tiếng Việt có dấu (`ĐÀ NẴNG` trùng `đà nẵng`); trùng trả `409`.

`POST /api/conversations/{id}/messages` là cách gửi thay thế WebSocket (dùng cho thực nghiệm so sánh REST với WS); tin gửi theo cách này vẫn được đẩy qua WebSocket tới mọi thành viên.

### 3.2. Ví dụ

**Đăng ký**

```http
POST /api/auth/register
Content-Type: application/json

{"username": "an", "password": "123456", "display_name": "Nguyễn An"}
```

```json
HTTP/1.1 201 Created
{
  "token": "Qm3x...43 ký tự URL-safe...",
  "user": {
    "username": "an", "display_name": "Nguyễn An", "status": "online",
    "status_msg": "", "avatar_color": "#2a9d8f"
  }
}
```

**Đăng ký trùng tên**

```json
HTTP/1.1 409 Conflict
{"detail": {"code": "conflict", "message": "Tên đăng nhập đã tồn tại."}}
```

**Đăng nhập sai mật khẩu**

```json
HTTP/1.1 401 Unauthorized
{"detail": {"code": "unauthorized", "message": "Sai tên đăng nhập hoặc mật khẩu."}}
```

**Sai mẫu `username` (422)**

```json
HTTP/1.1 422 Unprocessable Entity
{"detail": {"code": "bad_request", "message": "Dữ liệu gửi lên không hợp lệ.",
            "errors": [{"type": "string_pattern_mismatch", "loc": ["body", "username"],
                        "msg": "String should match pattern '^[a-z0-9_]+$'"}]}}
```

**Danh sách bạn bè**

```http
GET /api/buddies
Authorization: Bearer <token>
```

```json
{
  "buddies": [
    {"username": "binh", "display_name": "Trần Bình", "status": "online",
     "status_msg": "", "avatar_color": "#e76f51", "group_name": "Bạn bè"}
  ],
  "incoming": [
    {"username": "chi", "display_name": "Lê Chi", "status": "offline",
     "status_msg": "", "avatar_color": "#6d597a"}
  ],
  "outgoing": []
}
```

**Mở hội thoại 1-1**

```http
POST /api/conversations/dm
Authorization: Bearer <token>

{"username": "binh"}
```

```json
{
  "id": 7, "kind": "dm", "name": "Trần Bình", "topic": "", "category": "",
  "members": ["an", "binh"], "last_message": null, "unread": 0
}
```

**Lấy lịch sử (phân trang ngược)**

```http
GET /api/conversations/7/messages?before_id=1042&limit=2
```

```json
[
  {"id": 1040, "conv_id": 7, "sender": "binh", "kind": "text", "text": "Hi", "created_at": "2026-03-01T08:15:00Z", "client_msg_id": null},
  {"id": 1041, "conv_id": 7, "sender": "an", "kind": "text", "text": "Chào :)", "created_at": "2026-03-01T08:15:10Z", "client_msg_id": "c-91f1"}
]
```

**Gửi tin bằng REST**

```http
POST /api/conversations/7/messages

{"text": "Chào Bình :)", "client_msg_id": "c-91f2"}
```

```json
HTTP/1.1 201 Created
{"id": 1042, "conv_id": 7, "sender": "an", "kind": "text", "text": "Chào Bình :)",
 "created_at": "2026-03-01T08:15:30Z", "client_msg_id": "c-91f2"}
```

**Không phải thành viên (403)**

```json
{"detail": {"code": "forbidden", "message": "Bạn không thuộc hội thoại này."}}
```

**Tạo nhóm**

```http
POST /api/groups

{"name": "Nhóm ôn thi", "members": ["binh", "chi"]}
```

```json
HTTP/1.1 201 Created
{"id": 12, "kind": "group", "name": "Nhóm ôn thi", "topic": "", "category": "",
 "members": ["an", "binh", "chi"], "last_message": null, "unread": 0}
```

**Vào phòng cộng đồng**

```http
POST /api/rooms/3/join
```

```json
{
  "conversation": {"id": 3, "kind": "room", "name": "Lập trình Python",
                   "topic": "Hỏi đáp, chia sẻ về Python", "category": "Công nghệ",
                   "members": ["an", "binh"], "last_message": null, "unread": 0},
  "members": [
    {"username": "an", "display_name": "Nguyễn An", "status": "online", "status_msg": "", "avatar_color": "#2a9d8f"},
    {"username": "binh", "display_name": "Trần Bình", "status": "online", "status_msg": "", "avatar_color": "#e76f51"}
  ]
}
```

## 4. WebSocket

### 4.1. Kết nối

```
GET /ws?token=<token>[&status=invisible]
```

- `status=invisible` (tuỳ chọn): đăng nhập ẩn. Server đặt trạng thái `invisible` *trước khi* phát `presence.update`, nên bạn bè không bao giờ thấy `online` thoáng qua. Giá trị khác `invisible` bị bỏ qua.
- **Kết nối đầu tiên** của một người dùng (chưa có kết nối nào khác) luôn đặt lại trạng thái: `invisible` nếu có `?status=invisible`, ngược lại `online` (xoá `away`/`busy`/`invisible` của phiên trước). Kết nối thêm (tab khác) giữ nguyên trạng thái hiện có, kể cả khi truyền `?status=invisible`.
- **Token trong URL và log:** vì trình duyệt không gắn được header `Authorization` cho WebSocket nên token đi trong query. Server cài bộ lọc log cho `uvicorn.error` và `uvicorn.access` để thay `token=<giá trị>` bằng `token=***` (có hiệu lực cả khi chạy `python -m xomchat` lẫn `uvicorn xomchat.main:app`). Khi đặt sau reverse proxy, cần che query string tương tự ở log của proxy.
- Token sai hoặc hết hạn: server đóng kết nối với mã **4401**; client **không** tự kết nối lại (phát sự kiện `auth.expired` và yêu cầu đăng nhập lại).
- **Đăng xuất:** `POST /api/auth/logout` đóng mọi kết nối mở bằng đúng token đó với mã **4401**, server không xử lý thêm lệnh trên các kết nối ấy. Kết nối mở bằng token khác của cùng người dùng được giữ nguyên.
- Mỗi frame là một đối tượng JSON, **tối đa 64 KiB** (65536 byte). Frame quá lớn hoặc không phải JSON hợp lệ bị trả `error` (`bad_request`) nhưng **kết nối vẫn giữ**.
- Chặn kích thước hai tầng: ứng dụng kiểm tra giới hạn 65536 byte (trả `error`); tầng truyền (uvicorn `ws_max_size` = 65536 + 1024 byte, đặt bởi `python -m xomchat`) đóng hẳn kết nối với mã **1009** (message too big) khi frame vượt hơn nữa. Client nên coi 1009 như lỗi không thể phục hồi cho frame đó.
- Một người dùng có thể mở nhiều kết nối (nhiều tab). Người dùng là `online` khi còn ít nhất một kết nối (trừ khi tự đặt `away`/`busy`/`invisible`).

### 4.2. Ba loại frame

**Lệnh từ client** (`id` do client sinh, mỗi lệnh một `id`):

```json
{"type": "msg.send", "id": "r-17", "data": {"conv_id": 7, "text": "Chào Bình :)", "client_msg_id": "c-91f2"}}
```

**Phản hồi thành công** (`ack`, trả lại đúng `id` của lệnh):

```json
{"type": "ack", "id": "r-17", "data": {"message": {"id": 1042, "conv_id": 7, "sender": "an", "kind": "text", "text": "Chào Bình :)", "created_at": "2026-03-01T08:15:30Z", "client_msg_id": "c-91f2"}}}
```

**Phản hồi lỗi** (`error`; `id` là `null` nếu frame không đọc được):

```json
{"type": "error", "id": "r-17", "code": "forbidden", "message": "Bạn không thuộc hội thoại này."}
```

```json
{"type": "error", "id": null, "code": "bad_request", "message": "Frame không phải JSON hợp lệ."}
```

**Sự kiện đẩy từ server** (không có `id`):

```json
{"type": "msg.new", "data": {"message": {"id": 1042, "conv_id": 7, "sender": "an", "kind": "text", "text": "Chào Bình :)", "created_at": "2026-03-01T08:15:30Z", "client_msg_id": "c-91f2"}}}
```

Mã lỗi trong frame `error` dùng chung bảng với REST (`bad_request`, `unauthorized`, `forbidden`, `not_found`, `conflict`, `rate_limited`) và thêm `internal` cho lỗi bất ngờ phía server (server ghi log, không đóng kết nối).

### 4.3. Lệnh client -> server

| Lệnh | `data` | `ack.data` |
|---|---|---|
| `ping` | `{}` | `{ts}` |
| `msg.send` | `conv_id`, `text`, `client_msg_id` | `{message}` |
| `typing` | `conv_id`, `is_typing` | `{}` |
| `buzz` | `conv_id` (chỉ dm) | `{}`; tối đa 1 lần / 10 giây / người gửi, vượt quá -> `rate_limited` |
| `presence.set` | `status` thuộc `online`/`away`/`busy`/`invisible`, `status_msg?` | `{user}` (`user` là `MeOut`) |

Ví dụ:

```json
{"type": "ping", "id": "r-1", "data": {}}
{"type": "ack", "id": "r-1", "data": {"ts": 1772352930.512}}

{"type": "typing", "id": "r-2", "data": {"conv_id": 7, "is_typing": true}}
{"type": "ack", "id": "r-2", "data": {}}

{"type": "buzz", "id": "r-3", "data": {"conv_id": 7}}
{"type": "ack", "id": "r-3", "data": {}}
{"type": "error", "id": "r-4", "code": "rate_limited", "message": "BUZZ quá nhanh, hãy đợi vài giây."}

{"type": "presence.set", "id": "r-5", "data": {"status": "busy", "status_msg": "Đang họp"}}
{"type": "ack", "id": "r-5", "data": {"user": {"username": "an", "display_name": "Nguyễn An", "status": "busy", "status_msg": "Đang họp", "avatar_color": "#2a9d8f"}}}
```

Gửi tin vượt giới hạn tốc độ (token bucket 5 tin/giây, tối đa dồn 10 tin, theo từng người dùng) trả `error` với `code = "rate_limited"`.

### 4.4. Sự kiện server -> client

| Sự kiện | `data` | Gửi tới |
|---|---|---|
| `msg.new` | `{message}` | Mọi kết nối của mọi thành viên (kể cả các tab khác của người gửi) |
| `presence.update` | `{username, status, status_msg}` | Bạn bè; `invisible` được phát như `offline` |
| `typing` | `{conv_id, username, is_typing}` | Các thành viên khác của hội thoại |
| `buzz` | `{conv_id, from}` | Người kia trong dm |
| `buddy.request` | `{from: User}` | Người được mời |
| `buddy.update` | `{buddy: Buddy}` hoặc `{removed: username}` | Cả hai bên |
| `conv.update` | `{conversation}` | Nhóm thay đổi: mọi thành viên; người mới vào phòng; người kia khi dm được tạo lần đầu |
| `conv.removed` | `{conv_id}` | Mọi kết nối (mọi tab) của người vừa rời nhóm/phòng, để đóng cửa sổ tương ứng |
| `room.presence` | `{conv_id, username, joined}` | Thành viên phòng |

Ví dụ:

```json
{"type": "presence.update", "data": {"username": "binh", "status": "offline", "status_msg": ""}}

{"type": "typing", "data": {"conv_id": 7, "username": "binh", "is_typing": true}}

{"type": "buzz", "data": {"conv_id": 7, "from": "binh"}}

{"type": "buddy.request", "data": {"from": {"username": "chi", "display_name": "Lê Chi", "status": "online", "status_msg": "", "avatar_color": "#6d597a"}}}

{"type": "buddy.update", "data": {"buddy": {"username": "chi", "display_name": "Lê Chi", "status": "online", "status_msg": "", "avatar_color": "#6d597a", "group_name": "Bạn bè"}}}
{"type": "buddy.update", "data": {"removed": "chi"}}

{"type": "conv.update", "data": {"conversation": {"id": 12, "kind": "group", "name": "Nhóm ôn thi", "topic": "", "category": "", "members": ["an", "binh", "chi"], "last_message": null, "unread": 0}}}

{"type": "room.presence", "data": {"conv_id": 3, "username": "binh", "joined": true}}

{"type": "conv.removed", "data": {"conv_id": 12}}
```

### 4.5. Trình tự gửi tin qua WebSocket

1. Client hiển thị ngay tin tạm (trạng thái `pending`) mang `client_msg_id`, rồi gửi `msg.send`.
2. Server kiểm tra thành viên và giới hạn tốc độ, **lưu DB trước**, sau đó phát `msg.new` tới mọi kết nối của mọi thành viên.
3. Server trả `ack` chứa `message` đã lưu cho kết nối gửi lệnh.
4. Client thay tin tạm bằng tin thật theo `client_msg_id`. `msg.new` có thể đến trước hoặc sau `ack`; client phải chống trùng theo `client_msg_id` / `id`.
5. Thành viên đang offline không nhận sự kiện; họ thấy tin qua `unread` (`GET /api/conversations`) và lịch sử (`GET /api/conversations/{id}/messages`).

### 4.6. Hành vi liên quan

- **Hiện diện:** mất kết nối cuối cùng của một người thì phát `presence.update` với `status = "offline"` tới bạn bè. Nếu người đó kết nối lại ngay trước khi việc phát chạy, server bỏ qua `offline`/`room.presence joined=false` đó và trạng thái cuối bạn bè thấy là `online`; giá trị `status` trong frame luôn được đọc ngay trước khi gửi. Người đặt `invisible` luôn được phát như `offline`.
- **Hội thoại nhóm:** tạo/mời/rời sinh tin `kind = "system"`; server phát `conv.update` rồi `msg.new` tới mọi thành viên còn lại. Người rời nhận thêm `conv.removed`. Nhóm hết người bị xoá.
- **Phòng:** để tránh bùng nổ O(N^2) ở phòng đông, vào/rời phòng **không** phát `conv.update` cho cả phòng. Người vào nhận `conv.update` (và `members` trong kết quả REST); thành viên khác nhận `room.presence` + `msg.new` (tin system). Người rời nhận `conv.removed`; thành viên còn lại nhận `room.presence` + `msg.new`.
- **dm:** `POST /api/conversations/dm` lần đầu phát `conv.update` cho người kia để hội thoại xuất hiện trước tin nhắn đầu tiên. dm vẫn gửi được sau khi huỷ kết bạn (hội thoại được giữ).
- **Chưa đọc (`unread`):** chỉ đếm tin có `id > last_read_id` do **người khác** gửi và không phải tin `system`; tin của chính mình và tin hệ thống không làm tăng `unread`.
- **Mời vào nhóm:** chỉ mời được người là bạn của người mời; mời người đã ở trong nhóm trả `409`, mời vào dm/phòng trả `404`.
- **Thời điểm phát sự kiện:** server chỉ phát sự kiện sau khi đã `commit` vào CSDL.
- **Phát sự kiện:** server gửi song song tới các kết nối đích; kết nối gửi lỗi bị gỡ khỏi bộ quản lý kết nối.
- **Kết nối lại:** sau khi kết nối lại, client tải lại `GET /api/conversations` (và lịch sử cần thiết) để bù các sự kiện bị lỡ.

## 5. Bảo mật

- Mật khẩu băm bằng `hashlib.scrypt` (n=2^14, r=8, p=1, dklen=64), salt ngẫu nhiên 16 byte, so sánh bằng `hmac.compare_digest`. Không lưu mật khẩu gốc.
- Token phiên: `secrets.token_urlsafe(32)`, lưu bảng `sessions`, hạn 7 ngày; đăng xuất xoá phiên và đóng WebSocket của phiên đó.
- CORS mặc định chỉ cho `http://localhost:5173` (đổi bằng biến môi trường `XOMCHAT_CORS`).
- Giới hạn: kích thước frame WebSocket 64 KiB; tin nhắn tối đa 2000 ký tự; gửi tin 5 tin/giây (burst 10); BUZZ 1 lần / 10 giây; đăng nhập sai 5 lần / 5 phút mỗi cặp (IP, username), 30 lần / 5 phút mỗi IP.
- Nội dung tin nhắn là văn bản thuần; frontend hiển thị bằng React (không dùng `dangerouslySetInnerHTML`) để tránh XSS.

## 6. Lược đồ CSDL (tóm tắt)

- `users(id, username UNIQUE, display_name, pw_hash, salt, status_msg, avatar_color, created_at)`
- `sessions(token PK, user_id FK, created_at, expires_at)`
- `buddies(user_id, buddy_id, state 'pending'|'accepted', group_name, created_at, PK(user_id, buddy_id))`: lời mời là 1 dòng `pending` từ người mời; khi chấp nhận có 2 dòng `accepted`.
- `conversations(id, kind, name, topic, category, owner_id, dm_key UNIQUE NULL, created_at)`; `dm_key = "<id nhỏ>:<id lớn>"`.
- `members(conv_id, user_id, role 'owner'|'member', last_read_id, joined_at, PK(conv_id, user_id))`
- `messages(id AUTOINCREMENT, conv_id, sender_id NULL, kind, text, client_msg_id, created_at)` và chỉ mục `(conv_id, id)`.
- SQLite: `PRAGMA foreign_keys=ON`, `journal_mode=WAL`.

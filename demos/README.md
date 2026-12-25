# Bộ demo lập trình mạng của XómChat

Các chương trình nhỏ chạy trong terminal, mỗi chương trình minh hoạ một kỹ
thuật: socket TCP, ba mô hình server đồng thời, UDP, đóng khung và WebSocket.

## Chuẩn bị

Cần Python >= 3.10. Mọi lệnh chạy từ **thư mục gốc** của dự án, sau khi đã tạo
môi trường ảo và cài thư viện.

```sh
# Linux / macOS
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m demos --help
```

```bat
:: Windows
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m demos --help
```

Phần dưới viết theo Linux/macOS. Trên Windows chỉ cần thay `.venv/bin/python`
bằng `.venv\Scripts\python`.

## Cách dùng chung

```sh
.venv/bin/python -m demos <demo> server
.venv/bin/python -m demos <demo> client     # ở terminal khác
```

- `--host` (mặc định 127.0.0.1), `--port` (mặc định 9000; `ws-*` là 9010).
- Server nhận `--port 0` để lấy cổng ngẫu nhiên, và `--quiet` để chỉ in cảnh
  báo. Dòng đầu tiên luôn là `Đang nghe tại <host>:<port>`.
- Dừng server bằng Ctrl+C.
- Client đọc từng dòng bạn gõ. Kết thúc bằng Ctrl+D (Linux/macOS) hoặc Ctrl+Z
  rồi Enter (Windows).
- Mã thoát: 0 bình thường, 1 lỗi mạng, 2 sai tham số, 130 khi client bị
  Ctrl+C.

Vì các demo dùng chung cổng mặc định, hãy dừng server này trước khi chạy server
khác.

Các kết quả dưới đây chép từ lần chạy thật trên Linux. Giờ, cổng phía client và
thời gian (ms) sẽ khác trên máy bạn.

## echo-blocking: echo kiểu chặn

```sh
.venv/bin/python -m demos echo-blocking server
.venv/bin/python -m demos echo-blocking client    # terminal 2
.venv/bin/python -m demos echo-blocking client    # terminal 3
```

Gõ `tôi là client 1` ở terminal 2, rồi `tôi là client 2` ở terminal 3.

**Kết quả mong đợi.** Terminal 2 nhận lại dòng của mình ngay. Terminal 3 không
nhận gì cho tới khi terminal 2 thoát (Ctrl+D), sau đó mới hiện
`tôi là client 2`. Phía server:

```text
Đang nghe tại 127.0.0.1:9000
Nhấn Ctrl+C để dừng.
16:17:21 Kết nối từ 127.0.0.1:53770
16:17:24 Đóng kết nối 127.0.0.1:53770
16:17:24 Kết nối từ 127.0.0.1:53772
16:17:25 Đóng kết nối 127.0.0.1:53772
Đã dừng server.
```

**Quan sát:** server chỉ có một đường thực thi nên client thứ hai phải chờ trong
hàng đợi `listen`. Đây là lý do cần các mô hình đồng thời bên dưới.

## chat-threading, chat-selectors, chat-asyncio: phòng chat TCP

Ba server cùng luật phòng chat, chỉ khác cách phục vụ nhiều kết nối, và dùng
chung một client.

```sh
.venv/bin/python -m demos chat-threading server      # hoặc chat-selectors, chat-asyncio
.venv/bin/python -m demos chat client --nick an      # terminal 2
.venv/bin/python -m demos chat client --nick binh    # terminal 3
```

(`chat-asyncio client` cũng giống `chat client`.) Lần lượt gõ: an
`chào cả xóm`, binh `/list`, binh `chào an`, an `/quit`.

**Kết quả mong đợi**, terminal của an:

```text
* Chào khach1! Lệnh: /nick <tên>, /list, /quit
* khach1 đổi tên thành an
* khach2 đã vào phòng
* khach2 đổi tên thành binh
binh: chào an
* Tạm biệt
```

Terminal của binh, sau đó nhấn Ctrl+D:

```text
* Chào khach2! Lệnh: /nick <tên>, /list, /quit
* khach2 đổi tên thành binh
an: chào cả xóm
* Đang có 2 người: an, binh
* an đã rời phòng
* Tạm biệt
```

Server:

```text
Đang nghe tại 127.0.0.1:9000
Nhấn Ctrl+C để dừng.
16:16:28 Client 1 kết nối
16:16:29 Client 2 kết nối
16:16:31 Client 1 đã đóng
16:16:31 Client 2 đã đóng
Đã dừng server.
```

**Quan sát:** người gửi không nhận lại tin của mình; đổi sang server khác thì
kết quả phía client không đổi. Thêm `--echo` cho server để trả nguyên từng dòng
về người gửi (không có phòng), dùng khi đo đạc.

### So sánh ba mô hình server

| Tiêu chí | threading | selectors | asyncio |
|---|---|---|---|
| Số luồng | Một luồng nhận kết nối, thêm một luồng cho mỗi client | Một luồng | Một luồng, mỗi client một coroutine |
| Độ phức tạp mã | Đọc tuần tự, dễ hiểu; phải dùng khoá cho dữ liệu chung | Cao nhất: tự quản trạng thái, bộ đệm ghi, đăng ký sự kiện | Đọc gần như tuần tự, không cần khoá; phải nắm `async`/`await` |
| Client chậm, không chịu đọc | Các luồng phát tin kẹt ở lượt gửi cho nó, người nhận đứng sau phải chờ: cả phòng có thể khựng tối đa khoảng 5 giây rồi client chậm bị gỡ | Dồn vào bộ đệm riêng, người khác vẫn nhận; quá 1 MiB thì gỡ | Dồn vào bộ đệm của `StreamWriter`, người khác vẫn nhận; quá 1 MiB thì gỡ |
| Rủi ro chính | Tốn tài nguyên khi nhiều kết nối; lỗi đồng bộ | Một việc xử lý lâu làm đứng mọi người | Một lời gọi chặn làm đứng cả vòng lặp |
| Phù hợp khi | Ít kết nối, muốn mã đơn giản | Muốn kiểm soát chi tiết, học cơ chế ghép kênh | Nhiều kết nối chủ yếu chờ I/O, có thư viện async |

## udp: chat qua UDP

```sh
.venv/bin/python -m demos udp server
.venv/bin/python -m demos udp client --nick binh    # terminal 2
.venv/bin/python -m demos udp client --nick an      # terminal 3
```

Ở terminal của an gõ `chào cả xóm` rồi Ctrl+D, sau đó Ctrl+D ở terminal binh.

**Kết quả mong đợi** (binh, rồi an):

```text
an: chào cả xóm
Thống kê: nhận 1 gói, mất 0, đến muộn 0, trùng 0
```

```text
Thống kê: nhận 0 gói, mất 0, đến muộn 0, trùng 0
```

### Mô phỏng mất gói

`--seed` cố định bộ sinh số ngẫu nhiên, nên chạy lại đúng thứ tự dưới đây (khởi
động lại server, binh vào trước, không gõ thêm dòng nào) sẽ mất đúng các gói đó.

```sh
.venv/bin/python -m demos udp server --loss 0.3 --seed 1
.venv/bin/python -m demos udp client --nick binh              # terminal 2
.venv/bin/python -m demos udp client --nick an --burst 10     # terminal 3
```

Sau khi an gửi xong, nhấn Ctrl+D ở an rồi ở binh. Terminal của binh:

```text
an: tin số 2/10
an: tin số 4/10
an: tin số 5/10
an: tin số 8/10
! Mất 1 gói trước gói số 6
an: tin số 10/10
Thống kê: nhận 5 gói, mất 1, đến muộn 0, trùng 0
```

Server:

```text
Đang nghe tại 127.0.0.1:9000
Nhấn Ctrl+C để dừng.
16:17:11 udp: binh vào phòng từ ('127.0.0.1', 45154)
16:17:12 udp: an vào phòng từ ('127.0.0.1', 53313)
16:17:12 udp: mất 1 gói từ an
16:17:12 udp: mất 1 gói từ an
16:17:12 udp: mất 2 gói từ an
16:17:14 udp: an rời phòng
16:17:15 udp: binh rời phòng
Đã dừng server.
```

**Quan sát:**

- an gửi 10 tin, binh chỉ nhận 5 nhưng chỉ báo mất 1.
- Số thứ tự người nhận thấy do **server** gán, nên họ chỉ phát hiện được mất gói
  ở chiều server -> client. Gói mất ở chiều client -> server (4 gói trong log
  server) xảy ra trước khi được gán số nên không để lại khoảng trống.
- `--loss` áp cả hai chiều, nên tỉ lệ tin tới được người nhận là
  (1 - loss)^2; với 0.3 là khoảng 49%.
- "Số 6" trong cảnh báo là số của server, không phải "tin số 6" của an.
- UDP không gửi lại: tin đã mất là mất. Gói cuối cùng bị mất cũng không bị phát
  hiện.

Khi server dừng, `udp client` không biết (UDP không có kết nối) và vẫn thoát
với mã 0.

`udp server --echo` trả nguyên datagram, chỉ dành cho đo đạc (T7). Không dùng
chế độ này với `udp client`.

## framing: vì sao TCP cần đóng khung

```sh
.venv/bin/python -m demos framing
```

**Kết quả mong đợi** (tự chạy, không cần server):

```text
1. Gửi 3 lần, bên nhận gọi recv một lần
   recv -> 'Xin chàoBạn khoẻ không?Hẹn gặp lại'
   Ba thông điệp dính liền, không biết cắt ở đâu.
2. Một thông điệp tới làm nhiều mảnh
   recv 1 -> 'Chi�'
   recv 2 -> '��u nay cả xóm h�'
   recv 3 -> '�p ở nhà văn hoá'
   Giải mã từng mảnh làm hỏng ký tự bị cắt đôi.
3. Đóng khung theo dòng (kết thúc bằng \n)
   thông điệp -> 'Xin chào'
   thông điệp -> 'Bạn khoẻ không?'
   thông điệp -> 'Hẹn gặp lại'
   thông điệp -> 'Chiều nay cả xóm họp ở nhà văn hoá'
4. Đóng khung theo tiền tố độ dài 4 byte
   thông điệp -> 'Xin chào'
   thông điệp -> 'Bạn khoẻ không?'
   thông điệp -> 'Hẹn gặp lại'
   thông điệp -> 'Chiều nay cả xóm họp ở nhà văn hoá'
```

**Quan sát:** các ký tự `�` là chủ ý, do một ký tự tiếng Việt nhiều byte bị cắt
đôi. TCP là dòng byte, ứng dụng phải tự đánh dấu ranh giới.

## ws-websockets, ws-fastapi, ws-socketio: echo WebSocket

```sh
.venv/bin/python -m demos ws-websockets server    # hoặc ws-fastapi, ws-socketio
.venv/bin/python -m demos ws-websockets client    # cùng loại với server
```

Gõ `xin chào`, `cả xóm`.

**Kết quả mong đợi** khi chạy client của `ws-websockets`, `ws-fastapi`,
`ws-socketio` (mỗi khối một demo):

```text
xin chào  (1.47 ms)
cả xóm  (1.75 ms)
```

```text
xin chào  (1.70 ms)
cả xóm  (1.38 ms)
```

```text
xin chào  (2.63 ms)
cả xóm  (1.35 ms)
```

Server:

```text
Đang nghe tại 127.0.0.1:9010
Nhấn Ctrl+C để dừng.
16:16:42 ws-websockets: có client mới
Đã dừng server.
```

**Quan sát:** không phải tự đóng khung. Client WebSocket thuần không nói chuyện
được với server Socket.IO vì Socket.IO là một giao thức riêng nằm trên
WebSocket. Con số ms chỉ để minh hoạ, không dùng để so sánh hiệu năng. Nếu
server dừng giữa chừng, lần gửi tiếp theo báo `mất kết nối tới server`.

## Khi gặp lỗi

Chạy client khi chưa có server:

```text
Lỗi: không kết nối được tới 127.0.0.1:9999 ([Errno 111] Connection refused)
Đã chạy server chưa? Lệnh: python -m demos chat-asyncio server
```

(lệnh đã chạy: `.venv/bin/python -m demos chat client --port 9999`). Nếu server
báo không mở được cổng, cổng đó đang bận: dừng chương trình cũ hoặc dùng
`--port` khác ở cả server lẫn client.

## Trình diễn trong 5 phút

1. **Đóng khung (1 phút).** `.venv/bin/python -m demos framing`. Chỉ vào dính
   gói, vỡ gói và hai cách sửa.
2. **Chặn và đồng thời (2 phút).** Chạy `echo-blocking` với hai client để thấy
   client thứ hai phải chờ. Ctrl+C server, chạy `chat-asyncio server` với hai
   `chat client`, chat qua lại và gõ `/list`.
3. **UDP mất gói (1 phút).** Làm đúng mục "Mô phỏng mất gói", so số tin nhận
   được với số gói báo mất và log server.
4. **WebSocket (1 phút).** `ws-fastapi server` và `ws-fastapi client`; nói rõ
   đây là cách XómChat đẩy tin tới trình duyệt.

## Chạy kiểm thử

```sh
.venv/bin/python -m pytest demos/tests -q
.venv/bin/ruff check demos
```

Trên Windows: `.venv\Scripts\python -m pytest demos/tests -q` và
`.venv\Scripts\ruff check demos`. Các test Ctrl+C được bỏ qua trên Windows.

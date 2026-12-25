# XómChat

Ứng dụng chat web kiểu messenger cổ điển: nhắn tin riêng, nhóm, phòng công khai, trạng thái online và BUZZ. Máy chủ viết bằng Python (FastAPI, WebSocket, SQLite), giao diện viết bằng React.

- [Cài đặt](#cài-đặt)
- [Chạy ứng dụng](#chạy-ứng-dụng)
- [Hướng dẫn sử dụng](#hướng-dẫn-sử-dụng)
- [Khi gặp lỗi](#khi-gặp-lỗi)
- [Dành cho người phát triển](#dành-cho-người-phát-triển)

## Cài đặt

Cần Python từ 3.10, Node.js từ 22.12 và một trình duyệt bản mới (Chrome 117, Firefox 119, Safari 17.4 trở lên). Chạy các lệnh từ thư mục gốc của repo, chỉ cần làm một lần.

Linux, macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix web ci
npm --prefix web run build
```

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
npm --prefix web ci
npm --prefix web run build
```

Sau mỗi lần `git pull`, chạy lại các lệnh trên trừ lệnh đầu để cập nhật thư viện và giao diện.

## Chạy ứng dụng

Linux, macOS:

```sh
PYTHONPATH=server .venv/bin/python -m xomchat --static web/dist
hoặc
python3 .venv/bin/activate
cd ./server
python3 -m xomchat --static ../web/dist
```

Windows (PowerShell):

```powershell
$env:PYTHONPATH = "server"
.venv\Scripts\python -m xomchat --static web\dist
```

Mở [http://127.0.0.1:8765](http://127.0.0.1:8765). Nhấn Ctrl+C trong cửa sổ lệnh để dừng máy chủ.

| Tham số     | Ý nghĩa                       | Mặc định                              |
| ------------ | ------------------------------- | ---------------------------------------- |
| `--port`   | Cổng                           | `8765`                                 |
| `--host`   | Địa chỉ lắng nghe           | `127.0.0.1` (chỉ máy này)           |
| `--db`     | File dữ liệu SQLite           | `xomchat.db` ở thư mục đang đứng |
| `--static` | Thư mục giao diện đã build | không phục vụ giao diện              |

**Cho máy khác trong mạng LAN vào chat:** thêm `--host 0.0.0.0`, rồi mở `http://<IP của máy chủ>:8765` trên máy kia. Kết nối này không mã hóa, chỉ nên dùng trong mạng tin cậy.

**Xóa sạch dữ liệu:** dừng máy chủ rồi xóa `xomchat.db`, `xomchat.db-wal` và `xomchat.db-shm`. Lần chạy sau sẽ tạo lại dữ liệu trống cùng 6 phòng có sẵn.

## Hướng dẫn sử dụng

### Tài khoản

1. Ở trang đầu, bấm **Đăng ký**.
2. Nhập tên đăng nhập (3–20 ký tự: chữ thường không dấu, số, dấu gạch dưới), tên hiển thị và mật khẩu (ít nhất 6 ký tự).
3. Bấm **Đăng ký** để vào thẳng ứng dụng.

Hãy nhớ mật khẩu: ứng dụng chưa có chức năng đổi hay lấy lại mật khẩu.

Mỗi tab trình duyệt là một phiên riêng. Muốn chat thử một mình, mở hai tab và đăng nhập hai tài khoản. Đóng tab thì lần sau phải đăng nhập lại.

### Dãy phố

Phần trên cùng của màn hình là xóm: nhà bạn đứng đầu, rồi tới mỗi người bạn một nhà, sau đó là các nhóm và những phòng bạn đã vào. Bấm vào một nhà để mở cuộc trò chuyện. Nhà không đổi chỗ khi trạng thái đổi.

| Bạn thấy | Nghĩa là |
|---|---|
| Cửa sổ và đèn hiên sáng | Trực tuyến |
| Chỉ đèn hiên sáng | Vắng mặt |
| Đèn sáng sau cửa chớp khép | Đang bận |
| Nhà tối, bảng tên xám | Ngoại tuyến hoặc đang ẩn |
| Phong thư có số ở cửa | Số tin chưa đọc |
| Lời thoại ở cửa sổ | Tin vừa đến ở cuộc chat bạn không mở; ba chấm là đang gõ |
| Đốm sáng chạy trên dây | Một tin đang đi giữa nhà bạn và nơi đó |
| Nhà rung | BUZZ tới nhà đó |
| Khu tập thể | Nhóm: mỗi ô cửa là một thành viên (tối đa 6 ô), sáng khi người đó có mặt, xám xanh khi không biết |
| Cây đa, quán cà phê, quán net, sân khấu, lớp học, kiốt | Phòng theo danh mục Chung, Địa phương, Công nghệ, Giải trí, Học tập, danh mục khác; sáng khi có người |
| Cả xóm tối, ghi **Mất điện cả xóm** | Mất kết nối với máy chủ, trang đang tự nối lại |

- Xóm dài hơn màn hình thì cuộn ngang. Tin chưa đọc nằm ngoài khung có nút ở mép, bấm để cuộn tới.
- Bằng bàn phím: Tab tới dãy phố, rồi dùng phím mũi tên trái, phải (hoặc Home, End) để đi giữa các nhà, Enter để mở.
- Mảnh đất trống có bảng **Mời bạn** đưa bạn tới ô tìm bạn.
- Khi đang chat, dãy phố thấp lại. Bấm **Về đầu xóm** để đóng cuộc chat; trên điện thoại dùng nút mũi tên ở đầu cửa sổ chat.
- **Thu gọn** chỉ để lại một hàng bảng tên (không còn đốm sáng và lời thoại), **Mở dãy phố** để hiện lại. Trên điện thoại nút này chỉ có hình mũi tên.

### Nhà mình: hồ sơ và trạng thái

Bấm vào nhà của bạn, ngôi nhà đầu dãy có bảng **Nhà mình** (hoặc **Đang ẩn**).

- Chọn **Trực tuyến**, **Vắng mặt**, **Đang bận** hoặc **Ẩn**; chọn là áp dụng ngay. Khi ẩn, bạn bè thấy nhà bạn tắt đèn nhưng bạn vẫn nhắn tin được. Có thể ẩn ngay từ đầu bằng ô **Đăng nhập ẩn**.
- Sửa **Tên hiển thị** và **Câu trạng thái** rồi bấm **Lưu**.
- Ô **Âm báo khi có tin** bật hoặc tắt âm thanh.
- **Đăng xuất** cũng nằm trong hộp này.

### Bạn bè và tin nhắn riêng

Dưới dãy phố có ba danh sách **Tin nhắn**, **Bạn bè** và **Phòng**. Khi chưa mở cuộc chat và màn hình đủ rộng (từ 1000px), ba danh sách nằm cạnh nhau; còn lại là ba tab.

1. Ở **Bạn bè**, nhập tên vào ô tìm kiếm rồi bấm **Tìm**.
2. Bấm **Kết bạn**. Người kia thấy lời mời ở mục **Lời mời kết bạn** trong **Bạn bè** của họ và chọn **Đồng ý** hoặc **Từ chối**.
3. Khi đã là bạn, bấm vào tên trong danh sách để mở cuộc trò chuyện.

Lời mời chưa được trả lời nằm ở mục **Đang chờ đồng ý**, bấm **Thu hồi** để rút lại. Sau khi **Hủy kết bạn**, tin nhắn cũ vẫn còn và hai người vẫn nhắn được trong cuộc trò chuyện đó. Nút **Hủy kết bạn** ở đầu cửa sổ chat; trên điện thoại nó nằm trong **Tuỳ chọn**.

### Soạn tin

- **Enter** hoặc nút **Gửi** để gửi, **Shift+Enter** để xuống dòng. Mỗi tin tối đa 2000 ký tự.
- Bấm nút mặt cười để chọn biểu cảm, hoặc gõ tắt: `:)` `:D` `;)` `:(` `:((` `:P` `:O` `:*` `<3` `:|` `B-)` `=))`. Ký hiệu gõ tắt phải cách chữ bên cạnh bằng dấu cách.
- Địa chỉ bắt đầu bằng `http://` hoặc `https://` tự thành liên kết.
- **BUZZ!** (trên điện thoại là nút chuông) rung cửa sổ của người kia. Chỉ dùng được trong tin nhắn riêng, 10 giây một lần.
- Tin gửi hỏng có nút **Gửi lại** và **Bỏ**. Trước khi gửi lại, hãy chờ kết nối trở lại và xem tin đã tới chưa, vì tin có thể bị gửi hai lần.

### Nhóm và phòng

|                 | Nhóm                                                   | Phòng                                           |
| --------------- | ------------------------------------------------------- | ------------------------------------------------ |
| Ai vào được | Chỉ người được mời                               | Tất cả mọi người                            |
| Tạo ở đâu   | **Tin nhắn**, nút **Tạo nhóm**         | **Phòng**, nút **Tạo phòng**         |
| Thêm người   | Bấm **Mời**, chọn trong số bạn bè của bạn | Mọi người tự bấm vào phòng                |
| Rời đi        | Muốn quay lại phải được mời                      | Vào lại lúc nào cũng được                |

Khi người cuối cùng rời nhóm, nhóm và toàn bộ tin nhắn trong đó bị xóa. Tên phòng không được trùng nhau, không phân biệt chữ hoa và chữ thường.

Nút **Mời**, **Rời nhóm** hoặc **Rời phòng** và danh sách thành viên (nút hình người kèm số) ở đầu cửa sổ chat. Trên điện thoại các nút này nằm trong **Tuỳ chọn**.

## Khi gặp lỗi

| Hiện tượng                                                | Cách xử lý                                                                       |
| ------------------------------------------------------------ | ----------------------------------------------------------------------------------- |
| `--static: không thấy web/dist/index.html`               | Chưa build giao diện: chạy `npm --prefix web run build`                        |
| `No module named xomchat`                                  | Thiếu `PYTHONPATH=server`, hoặc đang không đứng ở thư mục gốc           |
| `address already in use`                                   | Cổng đang bận: dừng chương trình cũ hoặc thêm `--port 8766`             |
| Mở trang thấy "Không tìm thấy đường dẫn yêu cầu." | Máy chủ chạy thiếu `--static`                                                 |
| Bị chặn đăng nhập dù đúng mật khẩu                 | Đã sai 5 lần trong 5 phút: chờ 5 phút rồi thử lại                          |
| Báo gửi quá nhanh                                         | Giới hạn 5 tin mỗi giây, gửi dồn tối đa 10 tin                              |
| "Mất điện cả xóm"                                      | Kiểm tra máy chủ còn chạy không; trang tự nối lại và tải bù tin bị lỡ |

## Dành cho người phát triển

Cài thêm công cụ kiểm thử bằng `.venv/bin/python -m pip install -r requirements-dev.txt`. Trên Windows, thay `.venv/bin/` bằng `.venv\Scripts\` trong mọi lệnh dưới đây.

```sh
.venv/bin/python -m pytest -q       # kiểm thử máy chủ và demo
.venv/bin/ruff check .              # kiểm tra phong cách mã
npm --prefix web test               # kiểm thử giao diện
npm --prefix web run dev            # giao diện tự cập nhật khi sửa mã, http://localhost:5173
```

Lệnh `run dev` cần máy chủ đang chạy ở cổng 8765.

Lệnh sau tạo sẵn tài khoản thử `demo` (mật khẩu ghi trong [seed.py](server/scripts/seed.py)). Chỉ dùng cho dữ liệu phát triển:

```sh
.venv/bin/python server/scripts/seed.py --db xomchat-dev.db
```

| Thư mục                    | Nội dung                                                                                      |
| ---------------------------- | ---------------------------------------------------------------------------------------------- |
| [`server/`](server)         | Máy chủ và kiểm thử                                                                       |
| [`web/`](web/README.md)     | Giao diện React                                                                               |
| [`web-test/`](web-test)     | Trang HTML thuần để thử máy chủ khi không có Node.js: chạy với `--static web-test` |
| [`demos/`](demos/README.md) | Demo lập trình mạng chạy trong terminal: TCP, UDP, đóng khung, WebSocket                 |

Tài liệu: [giao thức REST và WebSocket](docs/PROTOCOL.md), [giải thích code máy chủ](docs/GIAI-THICH-BACKEND.md), [thiết kế giao diện web và `web-test`](docs/GIAO-DIEN.md).

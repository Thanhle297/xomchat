# Giao diện XómChat: nguồn tham khảo và bộ màu

Giao diện lấy cảm hứng từ Yahoo! Messenger, thời dân 8x và 9x dùng nhiều nhất. Có hai skin, đổi ở ô "Giao diện" của cửa sổ chính.

## 1. Ảnh đã xem và màu đo được

Màu đo trực tiếp từ điểm ảnh của ảnh chụp.

| Thời kỳ | Ảnh | Màu chính |
|---|---|---|
| Khoảng 2004, cửa sổ chat | [MajorGeeks](https://www.majorgeeks.com/files/image/1272.html) | Thanh tiêu đề `#ccc2ff` → `#6d6eb8`, viền `#58548f`, thân `#f4f6eb` |
| 8.1 (2007), danh sách bạn bè | [Wikipedia](https://en.wikipedia.org/wiki/File:Yahoo_Messenger_8.1.png) | Thanh tiêu đề `#c7baeb` → `#7d7dbc`, thân `#f4f5eb`, thanh menu `#c1c3bc`, nút xanh `#c1d0ec` |
| Đời sau, tím mận | [Bản mô phỏng của Mai Anh Bảo, ảnh trên Tinh tế](https://tinhte.vn/thread/website-giup-ban-on-lai-ky-niem-yahoo-messenger.4121787/) | Thanh tiêu đề `#98618f` → `#873d7a`, thân `#843a77`, nút Gửi `#5f176f` |

Lưu ý: ảnh tím mận là bản dựng lại theo trí nhớ của tác giả, không phải ảnh chụp phần mềm gốc, nên màu chỉ gần đúng.

## 2. Đặc điểm giữ lại

- Hai cửa sổ rời trên màn hình nền: danh sách bạn hẹp và cao, cửa sổ chat rộng.
- Thanh tiêu đề tím bóng, thanh menu, tab, hàng nút có hình, rồi mới tới danh sách nền trắng.
- Danh sách dạng cây gập/mở, có số người đang có mặt, ví dụ "Bạn bè (1/3)". Người online in đậm kèm mặt vàng, người offline mặt xám nhắm mắt. Câu trạng thái nằm sau tên.
- Tin nhắn dạng dòng chữ "tên: nội dung", không dùng bong bóng. BUZZ!! in đậm màu đỏ.
- Hình của bạn ở góc trên bên phải, hình của mình ở góc dưới. Dòng cuối ghi giờ nhận tin gần nhất.
- Gõ tắt `:x`, `:))`, `=))`, `:((`... thành biểu cảm.

## 3. Bộ màu của XómChat

| Vai trò | Biến CSS | Oải hương | Tím mận |
|---|---|---|---|
| Thanh tiêu đề | `--title` | `#c9c0fa` → `#6a66b8` | `#b184ab` → `#7c3570` |
| Viền cửa sổ | `--frame` | `#55528e` | `#5a1f52` |
| Thân cửa sổ | `--chrome` | `#f4f5ea` | `#843a77` |
| Thanh menu | `--menu` | `#cfd1c9` → `#c0c2ba` | `#843a77` |
| Liên kết, tên nhóm | `--link` | `#2f5fb3` | `#6e235f` |
| Dòng đang chọn | `--select` | `#d9d5f5` | `#e6cbe2` |
| Tên mình / tên người khác | `--nick-me`, `--nick-them` | `#26261f` / `#2a1fa8` | `#1b43b8` / `#b3201c` |

Dùng chung: chữ `#26261f`, chữ phụ `#5f6258`, cảnh báo và BUZZ `#c0231f`, mặt cười `#ffd042`. Chữ dùng Tahoma hoặc Verdana có sẵn trong máy.

## 4. Phần tự thiết kế

Không dùng tên, logo, ảnh biểu cảm hay âm thanh của Yahoo. Mặt cười đội nón lá, các hình nút và nền đồi cỏ trời xanh kiểu Windows XP (`web-test/nen.svg`) là tự vẽ, không dùng ảnh Bliss của Microsoft; 24 biểu cảm có cử động nhẹ (`web-test/bieu-cam.js`) cũng tự vẽ bằng SVG; tiếng BUZZ tạo bằng WebAudio.

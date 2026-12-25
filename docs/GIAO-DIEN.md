# Giao diện XómChat

Dự án có hai giao diện:

- [Giao diện web React (`web/`): "Xóm lên đèn"](#giao-diện-web-xóm-lên-đèn), giao diện chính.
- [Trang thử `web-test/`: nguồn tham khảo và bộ màu](#giao-diện-web-test-nguồn-tham-khảo-và-bộ-màu), lấy cảm hứng từ Yahoo! Messenger.

## Giao diện web "Xóm lên đèn"

### Ý tưởng

Ứng dụng là một con xóm: mỗi người bạn là một ngôi nhà ống, nhà sáng đèn là người đó đang có mặt. Hình ảnh gắn thẳng với phần lập trình mạng:

| Trong xóm | Trong mạng |
|---|---|
| Ngôi nhà | Một client |
| Dây điện nối các nhà | Kết nối WebSocket |
| Đốm sáng chạy dọc dây | Sự kiện `msg.new` (hoặc `ack` của tin mình gửi) |
| Mất điện cả xóm | Kết nối bị đóng; trang tự nối lại rồi đèn sáng lần lượt |

Trên hình, đốm sáng của tin riêng đi giữa hai nhà, tin nhóm và phòng đi giữa toà nhà đó và nhà mình. Thực tế mọi tin đều qua máy chủ; dây chỉ minh hoạ.

Bản mẫu tĩnh ban đầu: [mau-giao-dien-xom.html](mau-giao-dien-xom.html). Bản chạy thật có thể khác bản mẫu ở số đo và chi tiết.

### Bộ màu

Khai báo ở `web/src/styles/base.css`.

| Biến CSS | Mã | Dùng cho |
|---|---|---|
| `--sky-1` … `--sky-4` | `#14284e` `#2b5580` `#7fa0a8` `#e8b98a` | Trời chạng vạng trong dãy phố |
| `--light` | `#ffc84a` | Đèn (đang có mặt) và vòng tiêu điểm bàn phím |
| `--plate`, `--plate-soft` | `#17479e`, `#dce7f7` | Biển số nhà tráng men: nút chính, bảng tên; nền tin của mình |
| `--bell` | `#c92a22` | Chuông: BUZZ, chưa đọc, lỗi |
| `--lime`, `--paper` | `#f1f5f5`, `#ffffff` | Nền phụ, nền chính |
| `--ink`, `--ink-soft` | `#14233f`, `#51607a` | Chữ, chữ phụ |

Tường mỗi nhà pha từ màu đại diện (`avatar_color`) của người đó. Ô kính tắt đèn là `#0f1d3d`, ô cửa không rõ trạng thái là `#5d7390`.

### Chữ

- Phudu (chữ biển hiệu, dạng in hoa): tên ứng dụng ở trang đăng nhập, bảng tên nhà, chữ báo mất điện, nút chính, tên ở đầu cửa sổ chat.
- Be Vietnam Pro: mọi chỗ còn lại.

Hai phông theo giấy phép SIL Open Font License 1.1 (OFL-1.1), lấy từ gói `@fontsource-variable/phudu` và `@fontsource/be-vietnam-pro`, chỉ dùng tập con `latin` và `vietnamese`, đóng gói cùng giao diện nên không gọi Google Fonts.

### Ý nghĩa từng hình

| Trạng thái | Trên dãy phố |
|---|---|
| Trực tuyến | Cửa sổ và đèn hiên sáng |
| Vắng mặt | Chỉ đèn hiên sáng |
| Đang bận | Đèn sáng sau cửa chớp khép |
| Ngoại tuyến | Nhà tối, bảng tên xám |
| Mình đang ẩn | Nhà mình tối, bảng ghi "Đang ẩn" |
| Tin chưa đọc | Phong thư có số ở cửa |
| Tin vừa đến ở cuộc chat khác | Cửa sổ bật lời thoại 5 giây (tối đa 80 ký tự, 3 lời cùng lúc) |
| Đang gõ | Ba chấm trong lời thoại |
| Tin đi qua dây | Đốm sáng (tối đa 6 cùng lúc) |
| BUZZ | Đốm sáng chạy tới rồi nhà nhận rung |
| Nhóm | Khu tập thể, tối đa 6 ô cửa: sáng, tối, hoặc xám xanh khi không biết trạng thái |
| Phòng | Cây đa (Chung), quán cà phê (Địa phương), quán net (Công nghệ), sân khấu (Giải trí), lớp học (Học tập), kiốt (khác); sáng khi có người |
| Mất kết nối | Cả xóm tối, ghi "Mất điện cả xóm" |

### Chiều cao dãy phố

Lấy từ `web/src/components/Scene.jsx` và `Street.jsx`.

| Lúc | Cao |
|---|---|
| Đầu xóm (chưa mở chat) | `142 × tỉ lệ + 52` px; tỉ lệ = chiều cao cửa sổ / 680, giới hạn trong khoảng 0,8 đến 1,35 (166 đến 244px) |
| Đầu xóm, màn hình từ 760px trở xuống | Tỉ lệ luôn 0,8, cao 166px |
| Đang chat | 103px |
| Đang chat, đã thu gọn | 34px: chỉ bảng tên kèm chấm đèn và số tin chưa đọc |

### Nguyên tắc

1. Nhà không đổi chỗ khi trạng thái đổi: thứ tự theo nhóm bạn rồi `username`; hình dáng suy ra từ `username`. Danh sách bên dưới mới xếp theo tin mới nhất.
2. Chuyển động sinh ra từ sự kiện thật; ngoại lệ là đèn sáng lần lượt khi vừa vào xóm hoặc có điện lại.
3. Cái lạ dồn vào dãy phố; phần đọc và soạn tin giữ yên tĩnh.
4. Màu không phải tín hiệu duy nhất: mỗi nhà có `aria-label` đủ tên, trạng thái, số tin chưa đọc. Khi bật giảm chuyển động, đốm sáng và rung được thay bằng viền bảng tên trong 1 giây.

## Giao diện web-test: nguồn tham khảo và bộ màu

Phần này chỉ nói về trang `web-test/`.

Giao diện lấy cảm hứng từ Yahoo! Messenger, thời dân 8x và 9x dùng nhiều nhất. Có hai skin, đổi ở ô "Giao diện" của cửa sổ chính.

### 1. Ảnh đã xem và màu đo được

Màu đo trực tiếp từ điểm ảnh của ảnh chụp.

| Thời kỳ | Ảnh | Màu chính |
|---|---|---|
| Khoảng 2004, cửa sổ chat | [MajorGeeks](https://www.majorgeeks.com/files/image/1272.html) | Thanh tiêu đề `#ccc2ff` → `#6d6eb8`, viền `#58548f`, thân `#f4f6eb` |
| 8.1 (2007), danh sách bạn bè | [Wikipedia](https://en.wikipedia.org/wiki/File:Yahoo_Messenger_8.1.png) | Thanh tiêu đề `#c7baeb` → `#7d7dbc`, thân `#f4f5eb`, thanh menu `#c1c3bc`, nút xanh `#c1d0ec` |
| Đời sau, tím mận | [Bản mô phỏng của Mai Anh Bảo, ảnh trên Tinh tế](https://tinhte.vn/thread/website-giup-ban-on-lai-ky-niem-yahoo-messenger.4121787/) | Thanh tiêu đề `#98618f` → `#873d7a`, thân `#843a77`, nút Gửi `#5f176f` |

Lưu ý: ảnh tím mận là bản dựng lại theo trí nhớ của tác giả, không phải ảnh chụp phần mềm gốc, nên màu chỉ gần đúng.

### 2. Đặc điểm giữ lại

- Hai cửa sổ rời trên màn hình nền: danh sách bạn hẹp và cao, cửa sổ chat rộng.
- Thanh tiêu đề tím bóng, thanh menu, tab, hàng nút có hình, rồi mới tới danh sách nền trắng.
- Danh sách dạng cây gập/mở, có số người đang có mặt, ví dụ "Bạn bè (1/3)". Người online in đậm kèm mặt vàng, người offline mặt xám nhắm mắt. Câu trạng thái nằm sau tên.
- Tin nhắn dạng dòng chữ "tên: nội dung", không dùng bong bóng. BUZZ!! in đậm màu đỏ.
- Hình của bạn ở góc trên bên phải, hình của mình ở góc dưới. Dòng cuối ghi giờ nhận tin gần nhất.
- Gõ tắt `:x`, `:))`, `=))`, `:((`... thành biểu cảm.

### 3. Bộ màu của XómChat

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

### 4. Phần tự thiết kế

Không dùng tên, logo, ảnh biểu cảm hay âm thanh của Yahoo. Mặt cười đội nón lá, các hình nút và nền đồi cỏ trời xanh kiểu Windows XP (`web-test/nen.svg`) là tự vẽ, không dùng ảnh Bliss của Microsoft; 24 biểu cảm có cử động nhẹ (`web-test/bieu-cam.js`) cũng tự vẽ bằng SVG; tiếng BUZZ tạo bằng WebAudio.

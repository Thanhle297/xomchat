# Giao diện web XómChat

React 19 + Vite, viết bằng JavaScript và CSS thuần. Ngoài React, khi chạy chỉ cần thêm hai gói phông giấy phép OFL-1.1 (`@fontsource-variable/phudu`, `@fontsource/be-vietnam-pro`): chỉ có CSS và woff2, đóng gói sẵn khi build nên không cần mạng. Giao diện nói chuyện với máy chủ đúng theo [`docs/PROTOCOL.md`](../docs/PROTOCOL.md): REST cho thao tác một lần, WebSocket cho phần thời gian thực.

## Chạy

Cần Python từ 3.10 và Node.js từ 22.12. Các lệnh dưới đây viết cho PowerShell, chạy từ thư mục gốc của repo.

```powershell
# 1. Cài đặt (một lần)
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
npm --prefix web install

# 2. Build giao diện rồi để máy chủ phục vụ luôn
npm --prefix web run build
cd server
..\.venv\Scripts\python -m xomchat --static ..\web\dist
```

Mở <http://127.0.0.1:8765>. Phiên đăng nhập tách riêng theo tab, nên mở hai tab là chat thử được bằng hai tài khoản.

Khi sửa giao diện, cứ để máy chủ chạy như trên, mở thêm một cửa sổ lệnh ở thư mục gốc và chạy `npm --prefix web run dev`. Sau đó vào <http://localhost:5173>; sửa mã là trang tự cập nhật.

Kiểm thử: `npm --prefix web test`.

## Cấu trúc

| Tệp | Vai trò |
|---|---|
| `src/api.js` | Gọi REST, đổi lỗi của máy chủ thành `ApiError` |
| `src/socket.js` | WebSocket: ghép `ack` với lệnh theo `id`, ping, tự nối lại |
| `src/store.js` | Trạng thái và reducer thuần: gộp tin, chống trùng, đếm chưa đọc |
| `src/useChat.js` | Nối REST và WebSocket vào reducer, cung cấp thao tác và `signals` cho giao diện |
| `src/useRooms.js` | Tải danh sách phòng (15 giây một lần), dùng chung cho dãy phố và danh sách |
| `src/street.js` | Tính toán thuần cho dãy phố: hình dáng nhà, danh sách nhà, bố cục, dây, đường đi của tin |
| `src/transition.js` | Chuyển cảnh giữa đầu xóm và đang chat (View Transitions, nếu trình duyệt có) |
| `src/components/Street.jsx` | Dãy phố: nhà bấm được, đốm sáng, lời thoại, rung, bàn phím, thu gọn |
| `src/components/Scene.jsx` | Phần cảnh tĩnh (nhà xa, cột điện, dây, vỉa hè) và các hook đo kích thước |
| `src/components/House.jsx` | Hình SVG của nhà, khu tập thể, địa điểm và ảnh đại diện nhà nhỏ |
| `src/components/MyHouse.jsx` | Hộp thoại "Nhà mình": trạng thái, hồ sơ, âm báo, đăng xuất |
| `src/components/` (còn lại) | Đăng nhập, ba danh sách, cửa sổ chat, ô soạn tin, mảnh dùng chung |
| `src/styles/` | `base.css` (biến màu, phông, điều khiển chung), `street.css`, `sidebar.css`, `chat.css`, `login.css` |

## Dãy phố hoạt động thế nào

1. `streetItems(state, rooms)` biến trạng thái thành danh sách: nhà mình, bạn bè (xếp theo nhóm bạn rồi `username`), nhóm, phòng đã vào.
2. `layout()` tính vị trí và bề ngang từng nhà ra số, `Street.jsx` vẽ theo đó, không phải đo DOM sau khi vẽ.
3. `useChat` giữ 10 tín hiệu gần nhất trong `signals`, mỗi tin một lần dù về cả bằng `ack` lẫn `msg.new`. `Street` đổi mỗi tín hiệu thành đường đi (`signalRoute`) rồi cho đốm sáng chạy dọc dây.

Ý nghĩa các hình và bộ màu: [`docs/GIAO-DIEN.md`](../docs/GIAO-DIEN.md).

## Giới hạn hiện tại

- Hội thoại chỉ trả về `username`. Tên của người trong nhóm mà mình chưa kết bạn được tra qua `GET /api/users?q=`; không thấy thì hiện `username`.
- Máy chủ không chống trùng theo `client_msg_id`. Nếu mất mạng đúng lúc gửi rồi bấm "Gửi lại" trước khi lịch sử tải xong, tin có thể bị gửi hai lần.

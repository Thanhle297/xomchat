// Chuyển cảnh đầu xóm <-> đang chat bằng View Transitions, nơi nào không có thì
// đổi ngay.
import { flushSync } from "react-dom";

/** Chạy `update`; trả về promise hoàn tất việc cập nhật nếu có chuyển cảnh. */
export function switchScene(update) {
  if (
    !document.startViewTransition ||
    document.hidden ||
    matchMedia("(prefers-reduced-motion: reduce)").matches
  ) {
    update();
    return undefined;
  }
  const transition = document.startViewTransition(() => flushSync(update));
  // Chuyển cảnh bị bỏ dở (bấm liên tiếp, đổi cỡ cửa sổ) không phải là lỗi.
  transition.ready.catch(() => {});
  transition.finished.catch(() => {});
  return transition.updateCallbackDone;
}

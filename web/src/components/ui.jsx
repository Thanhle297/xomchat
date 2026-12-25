// Các mảnh giao diện dùng chung.
import { useLayoutEffect, useRef, useState } from "react";

// Ảnh đại diện giờ là nhà nhỏ; phần vẽ nằm trong House.jsx.
export { Avatar } from "./House.jsx";

const PATHS = {
  people: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c0-4 3-6 6.5-6s6.5 2 6.5 6M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14.5c2.2.8 3.5 2.7 3.5 5.5",
  close: "M6 6l12 12M18 6 6 18",
  back: "M15 5l-7 7 7 7",
  plus: "M12 5v14M5 12h14",
  smile: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8.5 14c1.8 2.4 5.2 2.4 7 0M9 9.5v.01M15 9.5v.01",
  down: "M12 5v14M6 13l6 6 6-6",
};

export function Icon({ name, size = 20 }) {
  return (
    <svg
      width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true"
      stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

/** Nút chạy một thao tác bất đồng bộ: khoá khi đang chạy, lỗi đưa ra onError. */
export function ActionButton({ action, onError, children, disabled, ...rest }) {
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      onError(error.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <button type="button" {...rest} disabled={busy || disabled} onClick={run}>
      {children}
    </button>
  );
}

// Chỗ nhận tiêu điểm khi nút đã mở hộp thoại không còn (rời nhóm...).
const FALLBACK_FOCUS = ".composer textarea, .sidebar .panel";

function returnFocus(opener) {
  const lost = () => document.activeElement === document.body;
  if (!lost()) return;
  if (opener?.isConnected) opener.focus();
  for (const element of document.querySelectorAll(FALLBACK_FOCUS)) {
    if (!lost()) return;
    element.focus(); // phần tử đang ẩn tự từ chối, thử cái kế tiếp
  }
}

/** Hộp thoại có biểu mẫu, dùng <dialog> chuẩn (tự giữ tiêu điểm, Esc để đóng). */
export function FormDialog({
  title, submitLabel, cancelLabel = "Hủy", danger, onSubmit, onClose, children,
}) {
  const ref = useRef(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Layout effect: cleanup chạy khi <dialog> còn trong DOM nên close() trả được tiêu điểm.
  useLayoutEffect(() => {
    const dialog = ref.current;
    const opener = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      // Đợi React gỡ xong: nút mở có thể mất cùng lượt với hộp thoại.
      queueMicrotask(() => dialog.open || returnFocus(opener));
    };
  }, []);

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await onSubmit(new FormData(event.target));
      onClose();
    } catch (failure) {
      setError(failure.message);
      setBusy(false);
    }
  };

  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <form onSubmit={submit}>
        <h2>{title}</h2>
        {children}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="button" onClick={onClose}>{cancelLabel}</button>
          <button className={`button ${danger ? "danger" : "primary"}`} disabled={busy}>
            {submitLabel}
          </button>
        </div>
      </form>
    </dialog>
  );
}

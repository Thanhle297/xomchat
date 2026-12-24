// Các mảnh giao diện dùng chung.
import { useEffect, useRef, useState } from "react";
import { initial, STATUS_LABEL, textOn } from "../format.js";

const PATHS = {
  chat: "M4 5h16v11H9l-5 4z",
  people: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c0-4 3-6 6.5-6s6.5 2 6.5 6M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14.5c2.2.8 3.5 2.7 3.5 5.5",
  room: "M3 11 12 4l9 7M5.5 9.5V20h13V9.5M10 20v-6h4v6",
  close: "M6 6l12 12M18 6 6 18",
  back: "M15 5l-7 7 7 7",
  send: "M4 12 20 4l-5 16-3.5-6.5z",
  plus: "M12 5v14M5 12h14",
  exit: "M14 4h5v16h-5M10 8l-4 4 4 4M6 12h9",
  sound: "M4 9.5v5h3.5L12 19V5L7.5 9.5zM15.5 9a4 4 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11",
  muted: "M4 9.5v5h3.5L12 19V5L7.5 9.5zM16 9.5l5 5M21 9.5l-5 5",
  smile: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8.5 14c1.8 2.4 5.2 2.4 7 0M9 9.5v.01M15 9.5v.01",
  edit: "M4 20l1-4L16 5l3 3L8 19z",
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

export function Avatar({ user, name, status, size = "" }) {
  const label = user?.display_name ?? name;
  const color = user?.avatar_color ?? "#355070";
  return (
    <span className={`avatar ${size}`} style={{ background: color, color: textOn(color) }}>
      <span aria-hidden="true">{initial(label)}</span>
      {status && <StatusDot status={status} />}
    </span>
  );
}

export function StatusDot({ status }) {
  return (
    <span className={`dot ${status}`} role="img" aria-label={STATUS_LABEL[status]} />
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

/** Hộp thoại có biểu mẫu, dùng <dialog> chuẩn (tự giữ tiêu điểm, Esc để đóng). */
export function FormDialog({ title, submitLabel, danger, onSubmit, onClose, children }) {
  const ref = useRef(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close();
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
          <button type="button" className="button" onClick={onClose}>Hủy</button>
          <button className={`button ${danger ? "danger" : "primary"}`} disabled={busy}>
            {submitLabel}
          </button>
        </div>
      </form>
    </dialog>
  );
}

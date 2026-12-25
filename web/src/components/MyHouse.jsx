// Hộp thoại "Nhà mình": trạng thái, hồ sơ, âm báo, đăng xuất.
import { useEffect, useRef, useState } from "react";
import { STATUS_LABEL } from "../format.js";
import { lightOf } from "../street.js";
import { MiniHouse } from "./House.jsx";
import { ActionButton, FormDialog } from "./ui.jsx";

const STATUSES = ["online", "away", "busy", "invisible"];
const MUTED_KEY = "xomchat.muted";

export default function MyHouse({ me, actions, onClose }) {
  return (
    <FormDialog
      title="Nhà mình" submitLabel="Lưu" cancelLabel="Đóng" onClose={onClose}
      onSubmit={(form) =>
        actions.updateMe({
          display_name: form.get("display_name"),
          status_msg: form.get("status_msg"),
        })
      }
    >
      <StatusPicker me={me} actions={actions} />
      <label>
        Tên hiển thị
        <input name="display_name" required maxLength={40} defaultValue={me.display_name} />
      </label>
      <label>
        Câu trạng thái
        <input name="status_msg" maxLength={100} defaultValue={me.status_msg} />
      </label>
      <SoundToggle />
      <ActionButton className="button logout" action={actions.logout} onError={actions.toast}>
        Đăng xuất
      </ActionButton>
    </FormDialog>
  );
}

/** Bốn ô hình nhà mình, chọn là áp dụng ngay. */
function StatusPicker({ me, actions }) {
  const [pending, setPending] = useState(null);
  const [error, setError] = useState("");
  const latest = useRef(0);
  const chosen = useRef(null);
  const selected = pending ?? me.status;

  // Hộp thoại mở ra thì tiêu điểm vào đúng ô đang chọn, không phải ô đầu tiên.
  // useEffect chạy sau layout effect của FormDialog, tức là sau showModal.
  useEffect(() => {
    chosen.current?.focus();
  }, []);

  const choose = async (status) => {
    const turn = ++latest.current;
    setPending(status);
    setError("");
    try {
      await actions.setStatus(status);
    } catch (failure) {
      if (turn === latest.current) setError(failure.message);
    }
    // Lỗi thì quay về trạng thái máy chủ đang giữ (me.status).
    if (turn === latest.current) setPending(null);
  };

  return (
    <fieldset>
      <legend>Trạng thái</legend>
      <div className="status-picker">
        {STATUSES.map((status) => (
          <label key={status}>
            <input
              ref={status === selected ? chosen : undefined}
              type="radio" name="status" value={status} checked={status === selected}
              onChange={() => choose(status)}
            />
            <span>
              <MiniHouse username={me.username} color={me.avatar_color} light={lightOf(status)} />
              {STATUS_LABEL[status]}
            </span>
          </label>
        ))}
      </div>
      <p className="hint">Chọn Ẩn: bạn bè thấy nhà bạn tắt đèn.</p>
      {error && <p className="error" role="alert">{error}</p>}
    </fieldset>
  );
}

function SoundToggle() {
  const [muted, setMuted] = useState(() => localStorage.getItem(MUTED_KEY) === "1");
  return (
    <label className="check">
      <input
        type="checkbox" checked={!muted}
        onChange={(event) => {
          localStorage.setItem(MUTED_KEY, event.target.checked ? "0" : "1");
          setMuted(!event.target.checked);
        }}
      />
      Âm báo khi có tin
    </label>
  );
}

import { useEffect, useRef, useState } from "react";
import { Icon } from "./ui.jsx";

const MAX_LENGTH = 2000;
const BUZZ_COOLDOWN = 10_000;
const TYPING_REPEAT = 2500; // nhắc lại "đang gõ" trước khi bên nhận tự ẩn (5 giây)
const EMOJI = [..."😀😄😂🤣😊😍😘😎🤔😮😢😭😡👍👎👏🙏💪❤🔥🎉🌹☕🍜"];

/** Kho bản nháp khoá theo tài khoản và hội thoại, chỉ nằm trong bộ nhớ. */
export function createDraftStore() {
  const map = new Map();
  const key = (user, convId) => JSON.stringify([user, convId]);
  return {
    get: (user, convId) => map.get(key(user, convId)) ?? "",
    set(user, convId, text) {
      if (text) map.set(key(user, convId), text);
      else map.delete(key(user, convId));
    },
    clear: () => map.clear(), // đăng xuất hoặc hết phiên: không giữ lại gì
  };
}

export const drafts = createDraftStore(); // mất khi tải lại trang

/** Đóng bảng nổi khi bấm ra ngoài `box` hoặc nhấn Esc (trả tiêu điểm về nút mở). */
export function useDismiss(open, box, close, opener) {
  useEffect(() => {
    if (!open) return undefined;
    const onPointerDown = (event) => {
      if (!box.current.contains(event.target)) close();
    };
    const onKeyDown = (event) => {
      if (event.key !== "Escape") return;
      if (box.current.contains(document.activeElement)) opener.current.focus();
      close();
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);
}

export default function Composer({ me, conv, actions, online }) {
  const [text, setText] = useState(() => drafts.get(me, conv.id));
  const [picking, setPicking] = useState(false);
  const [cooling, setCooling] = useState(false);
  const input = useRef(null);
  const typing = useRef({ sentAt: 0, idle: 0 });
  const emojiBox = useRef(null);
  const emojiButton = useRef(null);
  useDismiss(picking, emojiBox, () => setPicking(false), emojiButton);
  // Gọi người nhận bằng tên gọi (từ cuối); nhóm và phòng thì giữ nguyên tên.
  const placeholder =
    conv.kind === "dm"
      ? `Nhắn cho ${conv.name.trim().split(/\s+/).at(-1)}`
      : `Nhắn vào ${conv.name}`;

  const stopTyping = () => {
    clearTimeout(typing.current.idle);
    if (typing.current.sentAt) actions.typing(conv.id, false);
    typing.current.sentAt = 0;
  };
  // Rời hội thoại giữa chừng thì cũng báo ngừng gõ.
  useEffect(() => stopTyping, []);

  useEffect(() => {
    if (!cooling) return undefined;
    const timer = setTimeout(() => setCooling(false), BUZZ_COOLDOWN);
    return () => clearTimeout(timer);
  }, [cooling]);

  const change = (value) => {
    setText(value);
    drafts.set(me, conv.id, value);
    if (!value.trim()) {
      stopTyping();
      return;
    }
    const now = Date.now();
    if (now - typing.current.sentAt > TYPING_REPEAT) {
      typing.current.sentAt = now;
      actions.typing(conv.id, true);
    }
    clearTimeout(typing.current.idle);
    typing.current.idle = setTimeout(stopTyping, TYPING_REPEAT + 1000);
  };

  const submit = (event) => {
    event?.preventDefault();
    if (!text.trim()) return;
    stopTyping();
    actions.send(conv.id, text);
    setText("");
    drafts.set(me, conv.id, "");
    setPicking(false);
    input.current.focus();
  };

  const onKeyDown = (event) => {
    // isComposing: Enter đang chốt chữ của bộ gõ tiếng Việt thì chưa gửi.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      submit(event);
    }
  };

  const insert = (emoji) => {
    const { selectionStart: start, selectionEnd: end } = input.current;
    const next = text.slice(0, start) + emoji + text.slice(end);
    if (next.length <= MAX_LENGTH) change(next);
    input.current.focus();
  };

  const buzz = async () => {
    setCooling(true);
    try {
      await actions.buzz(conv.id);
    } catch (error) {
      actions.toast(error.message);
      if (error.code !== "rate_limited") setCooling(false);
    }
  };

  return (
    <form className="composer" onSubmit={submit}>
      <div className="emoji-wrap" ref={emojiBox}>
        <button
          type="button" className="icon-button" ref={emojiButton} aria-label="Biểu tượng cảm xúc"
          aria-expanded={picking} onClick={() => setPicking(!picking)}
        >
          <Icon name="smile" />
        </button>
        {/* Bảng đứng sau nút trong DOM để Tab từ nút đi thẳng vào bảng. */}
        {picking && (
          <div className="emoji" role="group" aria-label="Biểu tượng cảm xúc">
            {EMOJI.map((e) => (
              <button key={e} type="button" onClick={() => insert(e)}>{e}</button>
            ))}
          </div>
        )}
      </div>
      {conv.kind === "dm" && (
        <>
          <button
            type="button" className={`buzz ${cooling ? "cooling" : ""}`}
            disabled={cooling || !online} onClick={buzz}
            aria-label={cooling ? "BUZZ! Đang chờ" : "BUZZ!"}
            title="Rung cửa sổ của người kia (10 giây một lần)"
          >
            <span className="bell-push" aria-hidden="true">
              <i />
              {cooling && (
                <svg viewBox="0 0 36 36">
                  <circle cx="18" cy="18" r="16" pathLength="100" />
                </svg>
              )}
            </span>
            <span className="buzz-word" aria-hidden="true">BUZZ!</span>
          </button>
          <span className="sr-only" role="status">
            {cooling && "Chờ 10 giây mới BUZZ lại được."}
          </span>
        </>
      )}
      <textarea
        ref={input} rows={1} value={text} maxLength={MAX_LENGTH} autoFocus
        aria-label="Nội dung tin nhắn" placeholder={placeholder}
        onChange={(event) => change(event.target.value)} onKeyDown={onKeyDown}
      />
      {text.length > MAX_LENGTH - 200 && (
        <span className="counter">{MAX_LENGTH - text.length}</span>
      )}
      <button className="button primary send" disabled={!text.trim()}>Gửi</button>
    </form>
  );
}

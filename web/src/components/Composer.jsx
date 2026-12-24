import { useEffect, useRef, useState } from "react";
import { Icon } from "./ui.jsx";

const MAX_LENGTH = 2000;
const BUZZ_COOLDOWN = 10_000;
const TYPING_REPEAT = 2500; // nhắc lại "đang gõ" trước khi bên nhận tự ẩn (5 giây)
const EMOJI = [..."😀😄😂🤣😊😍😘😎🤔😮😢😭😡👍👎👏🙏💪❤🔥🎉🌹☕🍜"];

const drafts = new Map(); // bản nháp theo hội thoại, mất khi tải lại trang

export default function Composer({ conv, actions, online }) {
  const [text, setText] = useState(() => drafts.get(conv.id) ?? "");
  const [picking, setPicking] = useState(false);
  const [cooling, setCooling] = useState(false);
  const input = useRef(null);
  const typing = useRef({ sentAt: 0, idle: 0 });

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
    drafts.set(conv.id, value);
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
    drafts.delete(conv.id);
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
      {picking && (
        <div className="emoji" role="group" aria-label="Biểu tượng cảm xúc">
          {EMOJI.map((e) => (
            <button key={e} type="button" onClick={() => insert(e)}>{e}</button>
          ))}
        </div>
      )}
      <button
        type="button" className="icon-button" aria-label="Biểu tượng cảm xúc"
        aria-expanded={picking} onClick={() => setPicking(!picking)}
      >
        <Icon name="smile" />
      </button>
      {conv.kind === "dm" && (
        <button
          type="button" className="button buzz" disabled={cooling || !online} onClick={buzz}
          title="Rung cửa sổ của người kia (10 giây một lần)"
        >
          BUZZ!
        </button>
      )}
      <textarea
        ref={input} rows={1} value={text} maxLength={MAX_LENGTH} autoFocus
        aria-label="Nội dung tin nhắn" placeholder="Nhập tin nhắn"
        onChange={(event) => change(event.target.value)} onKeyDown={onKeyDown}
      />
      {text.length > MAX_LENGTH - 200 && (
        <span className="counter">{MAX_LENGTH - text.length}</span>
      )}
      <button className="button primary" disabled={!text.trim()} aria-label="Gửi">
        <Icon name="send" size={18} />
      </button>
    </form>
  );
}

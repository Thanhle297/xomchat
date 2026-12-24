import { Fragment, useEffect, useLayoutEffect, useRef, useState } from "react";
import { formatDay, formatTime, parseText, STATUS_LABEL } from "../format.js";
import { dmPeer } from "../store.js";
import Composer from "./Composer.jsx";
import { ConvAvatar } from "./Sidebar.jsx";
import { ActionButton, Avatar, FormDialog, Icon } from "./ui.jsx";

const GROUP_GAP = 5 * 60 * 1000; // tin cách nhau dưới 5 phút thì gộp một cụm

export default function ChatWindow({ conv, chat }) {
  const { state, actions, shake } = chat;
  const [dialog, setDialog] = useState(null); // invite | leave | unfriend
  const [showMembers, setShowMembers] = useState(false);
  const frame = useRef(null);
  const nameOf = (name) => state.people[name]?.display_name ?? name;

  const peerName = conv.kind === "dm" ? dmPeer(conv, state.me) : null;
  const peer = state.people[peerName];
  const isBuddy = state.buddies.some((b) => b.username === peerName);
  const typing = (state.typing[conv.id] ?? []).map(nameOf);

  // Rung cửa sổ khi bị BUZZ (kể cả khi vừa mở hội thoại từ thông báo).
  const buzzed = shake.convId === conv.id ? shake.count : 0;
  useEffect(() => {
    if (!buzzed) return;
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    frame.current.animate(
      calm
        ? [{ opacity: 0.4 }, { opacity: 1 }]
        : [0, -9, 8, -7, 6, -4, 3, 0].map((x) => ({ transform: `translateX(${x}px)` })),
      { duration: 500 },
    );
  }, [buzzed]);

  let subtitle = conv.topic || `${conv.members.length} thành viên`;
  if (conv.kind === "dm") {
    subtitle = isBuddy
      ? [STATUS_LABEL[peer?.status], peer?.status_msg].filter(Boolean).join(" · ")
      : "Không còn là bạn bè";
  }

  return (
    <main className="chat" ref={frame}>
      <header className="chat-header">
        <button
          type="button" className="icon-button back" aria-label="Về danh sách"
          onClick={() => actions.openConv(null)}
        >
          <Icon name="back" />
        </button>
        <ConvAvatar conv={conv} peer={peer} showStatus={isBuddy} />
        <div className="chat-title">
          <h2 className="ellipsis">{conv.name}</h2>
          <p className="ellipsis">{subtitle}</p>
        </div>
        {conv.kind === "dm" && isBuddy && (
          <button type="button" className="button small" onClick={() => setDialog("unfriend")}>
            Hủy kết bạn
          </button>
        )}
        {conv.kind !== "dm" && (
          <>
            <button
              type="button" className="button small" aria-expanded={showMembers}
              onClick={() => setShowMembers(!showMembers)}
            >
              <Icon name="people" size={16} /> {conv.members.length}
              <span className="sr-only"> thành viên</span>
            </button>
            {conv.kind === "group" && (
              <button type="button" className="button small" onClick={() => setDialog("invite")}>
                Mời
              </button>
            )}
            <button type="button" className="button small" onClick={() => setDialog("leave")}>
              Rời {conv.kind === "room" ? "phòng" : "nhóm"}
            </button>
          </>
        )}
      </header>

      <div className="chat-body">
        <section className="chat-main">
          <MessageList conv={conv} state={state} actions={actions} nameOf={nameOf} />
          <p className="typing" aria-live="polite">
            {typing.length > 2
              ? `${typing.length} người đang gõ…`
              : typing.length > 0 && `${typing.join(" và ")} đang gõ…`}
          </p>
          <Composer conv={conv} actions={actions} online={state.connection === "online"} />
        </section>
        {showMembers && conv.kind !== "dm" && (
          <Members conv={conv} state={state} />
        )}
      </div>

      {dialog === "invite" && (
        <InviteDialog
          conv={conv} state={state} actions={actions} nameOf={nameOf}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog === "leave" && (
        <FormDialog
          danger title={`Rời ${conv.name}?`} submitLabel="Rời đi"
          onClose={() => setDialog(null)} onSubmit={() => actions.leave(conv)}
        >
          <p>
            {conv.kind === "room"
              ? "Bạn sẽ không nhận tin của phòng này nữa. Bạn có thể vào lại bất cứ lúc nào."
              : conv.members.length === 1
                ? "Bạn là người cuối cùng, nên nhóm và toàn bộ tin nhắn sẽ bị xóa."
                : "Muốn quay lại, bạn cần một thành viên trong nhóm mời."}
          </p>
        </FormDialog>
      )}
      {dialog === "unfriend" && (
        <FormDialog
          danger title={`Hủy kết bạn với ${conv.name}?`} submitLabel="Hủy kết bạn"
          onClose={() => setDialog(null)} onSubmit={() => actions.removeBuddy(peerName)}
        >
          <p>Tin nhắn cũ vẫn được giữ và hai bạn vẫn nhắn được trong cuộc trò chuyện này.</p>
        </FormDialog>
      )}
    </main>
  );
}

function InviteDialog({ conv, state, actions, nameOf, onClose }) {
  const candidates = state.buddies.filter((b) => !conv.members.includes(b.username));
  return (
    <FormDialog
      title="Mời vào nhóm" submitLabel="Mời" onClose={onClose}
      onSubmit={(form) => {
        if (!form.get("username")) throw new Error("Hãy chọn một người.");
        return actions.invite(conv.id, form.get("username"));
      }}
    >
      {candidates.length === 0 && <p className="hint">Mọi bạn bè của bạn đều đã ở trong nhóm.</p>}
      {candidates.map(({ username }) => (
        <label key={username} className="check">
          <input type="radio" name="username" value={username} />
          {nameOf(username)}
        </label>
      ))}
    </FormDialog>
  );
}

function Members({ conv, state }) {
  const buddies = new Set(state.buddies.map((b) => b.username));
  return (
    <aside className="members" aria-label="Thành viên">
      <h3>Thành viên</h3>
      <ul>
        {conv.members.map((name) => {
          const user = state.people[name];
          // Máy chủ chỉ báo trạng thái của bạn bè và người cùng phòng.
          const known = conv.kind === "room" || buddies.has(name) || name === state.me.username;
          return (
            <li key={name}>
              <Avatar user={user} name={name} size="small" status={known ? user?.status : undefined} />
              <span className="ellipsis">{user?.display_name ?? name}</span>
              {name === state.me.username && <span className="muted">Bạn</span>}
            </li>
          );
        })}
      </ul>
    </aside>
  );
}

// --- Danh sách tin ------------------------------------------------------------

function MessageList({ conv, state, actions, nameOf }) {
  const { items, loaded, hasMore } = state.threads[conv.id];
  const box = useRef(null);
  const atBottom = useRef(true);
  const anchor = useRef(null); // chiều cao trước khi chèn tin cũ
  const [behind, setBehind] = useState(false);
  const last = items.at(-1);
  const lastKey = last && (last.id ?? last.client_msg_id);

  const toBottom = () => {
    box.current.scrollTop = box.current.scrollHeight;
    setBehind(false);
  };

  // Chèn tin cũ vào đầu: giữ nguyên chỗ đang đọc.
  useLayoutEffect(() => {
    if (anchor.current === null) return;
    box.current.scrollTop += box.current.scrollHeight - anchor.current;
    anchor.current = null;
  }, [items]);

  // Tin mới ở cuối: cuộn theo nếu đang ở cuối hoặc chính mình vừa gửi.
  useLayoutEffect(() => {
    if (!last) return;
    if (atBottom.current || last.sender === state.me.username) toBottom();
    else setBehind(true);
  }, [lastKey, last?.error]);

  const onScroll = () => {
    const { scrollHeight, scrollTop, clientHeight } = box.current;
    atBottom.current = scrollHeight - scrollTop - clientHeight < 60;
    if (atBottom.current) setBehind(false);
  };

  const loadOlder = async () => {
    const height = box.current.scrollHeight;
    const load = actions.loadOlder(conv.id);
    anchor.current = height;
    try {
      await load;
    } catch (error) {
      anchor.current = null;
      throw error;
    }
  };

  return (
    <div className="messages-wrap">
      <div className="messages" ref={box} onScroll={onScroll} role="log" aria-label="Tin nhắn" tabIndex={0}>
        {hasMore && (
          <ActionButton className="button small older" action={loadOlder} onError={actions.toast}>
            Xem tin cũ hơn
          </ActionButton>
        )}
        {!loaded && <p className="hint">Đang tải tin nhắn…</p>}
        {loaded && items.length === 0 && (
          <p className="hint">Chưa có tin nhắn. Hãy gửi lời chào đầu tiên.</p>
        )}
        {items.map((message, i) => {
          const previous = items[i - 1];
          const newDay =
            !previous || formatDay(previous.created_at) !== formatDay(message.created_at);
          return (
            <Fragment key={message.client_msg_id && message.sender === state.me.username
              ? message.client_msg_id : message.id}
            >
              {newDay && <p className="day">{formatDay(message.created_at)}</p>}
              <Message
                message={message}
                user={state.people[message.sender]}
                name={message.sender && nameOf(message.sender)}
                mine={message.sender === state.me.username}
                first={newDay || startsGroup(previous, message)}
                showName={conv.kind !== "dm"}
                actions={actions}
              />
            </Fragment>
          );
        })}
      </div>
      {behind && (
        <button type="button" className="button primary to-bottom" onClick={toBottom}>
          <Icon name="down" size={16} /> Tin mới
        </button>
      )}
    </div>
  );
}

function startsGroup(previous, message) {
  return (
    previous.kind !== "text" ||
    previous.sender !== message.sender ||
    new Date(message.created_at) - new Date(previous.created_at) > GROUP_GAP
  );
}

function Message({ message, user, name, mine, first, showName, actions }) {
  if (message.kind === "system") {
    return <p className="system">{message.text} · {formatTime(message.created_at)}</p>;
  }
  if (message.kind === "buzz") {
    return (
      <p className="buzz-line">
        <strong>BUZZ!</strong> {mine ? "Bạn" : name} · {formatTime(message.created_at)}
      </p>
    );
  }
  const pending = !message.id;
  return (
    <div className={`message ${mine ? "mine" : ""} ${first ? "first" : ""}`}>
      {!mine && (first ? <Avatar user={user} name={name} size="small" /> : <span className="avatar-gap" />)}
      <div className="message-main">
        {first && !mine && showName && <span className="sender">{name}</span>}
        <div className={`bubble ${pending ? "pending" : ""} ${message.error ? "failed" : ""}`}>
          {/* React tự thoát ký tự HTML nên nội dung luôn là văn bản thuần. */}
          {parseText(message.text).map((part, i) =>
            part.type === "link" ? (
              <a key={i} href={part.value} target="_blank" rel="noopener noreferrer">
                {part.value}
              </a>
            ) : (
              part.value
            ),
          )}
          <time>{pending && !message.error ? "Đang gửi" : formatTime(message.created_at)}</time>
        </div>
        {message.error && (
          <p className="error" role="alert">
            Chưa gửi được: {message.error}{" "}
            <button
              type="button" className="link"
              onClick={() => actions.send(message.conv_id, message.text, message.client_msg_id)}
            >
              Gửi lại
            </button>{" "}
            <button
              type="button" className="link"
              onClick={() => actions.discard(message.conv_id, message.client_msg_id)}
            >
              Bỏ
            </button>
          </p>
        )}
      </div>
    </div>
  );
}

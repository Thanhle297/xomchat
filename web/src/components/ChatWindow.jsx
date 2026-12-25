import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { formatDay, formatTime, parseText, STATUS_LABEL } from "../format.js";
import { dmPeer } from "../store.js";
import { lightOf, streetItems } from "../street.js";
import Composer, { useDismiss } from "./Composer.jsx";
import { ConvAvatar, MiniHouse } from "./House.jsx";
import { ActionButton, Avatar, FormDialog, Icon } from "./ui.jsx";

const GROUP_GAP = 5 * 60 * 1000; // tin cách nhau dưới 5 phút thì gộp một cụm

export default function ChatWindow({ conv, chat }) {
  const { state, actions, shake } = chat;
  const [dialog, setDialog] = useState(null); // invite | leave | unfriend
  const [showMembers, setShowMembers] = useState(false);
  const frame = useRef(null);
  const membersButton = useRef(null);
  const menuButton = useRef(null);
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

  // Ô cửa khu tập thể tính cùng một quy tắc với dãy phố.
  const windows = useMemo(
    () =>
      conv.kind === "group"
        ? streetItems(state, null).find((item) => item.convId === conv.id)?.windows
        : undefined,
    [conv, state.me, state.buddies, state.people],
  );

  let subtitle = conv.topic || `${conv.members.length} thành viên`;
  if (conv.kind === "dm") {
    subtitle = isBuddy
      ? [STATUS_LABEL[peer?.status], peer?.status_msg].filter(Boolean).join(". ")
      : "Không còn là bạn bè";
  }

  // Một danh sách cho cả hàng nút (màn rộng) lẫn menu "Tuỳ chọn" (điện thoại).
  const headerActions = [];
  if (conv.kind === "dm") {
    if (isBuddy) {
      headerActions.push({ key: "unfriend", label: "Hủy kết bạn", run: () => setDialog("unfriend") });
    }
  } else {
    headerActions.push({
      key: "members",
      label: `Thành viên (${conv.members.length})`,
      expanded: showMembers,
      run: () => setShowMembers(!showMembers),
    });
    if (conv.kind === "group") {
      headerActions.push({ key: "invite", label: "Mời", run: () => setDialog("invite") });
    }
    headerActions.push({
      key: "leave",
      label: `Rời ${conv.kind === "room" ? "phòng" : "nhóm"}`,
      run: () => setDialog("leave"),
    });
  }

  const closeMembers = () => {
    setShowMembers(false);
    // Trả tiêu điểm về nút đang nhìn thấy (nút ở hàng ngang hoặc nút menu).
    const opener = membersButton.current?.offsetParent ? membersButton : menuButton;
    opener.current?.focus();
  };

  // Esc đóng bảng thành viên khi tiêu điểm ở trong bảng, ở nút mở hoặc chưa ở đâu.
  useEffect(() => {
    if (!showMembers) return undefined;
    const onKeyDown = ({ key, target }) => {
      // Hộp thoại đang mở thì Esc là của hộp thoại.
      if (key !== "Escape" || document.querySelector("dialog[open]")) return;
      const fromMenu =
        target === menuButton.current && target.getAttribute("aria-expanded") !== "true";
      if (
        fromMenu || target === membersButton.current || target === document.body ||
        target.closest(".members")
      ) {
        closeMembers();
      }
    };
    // Pha capture: chạy trước khi menu "Tuỳ chọn" kịp tự đóng.
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [showMembers]);

  return (
    <main className="chat" ref={frame}>
      <header className="chat-header">
        <button
          type="button" className="icon-button back" aria-label="Về đầu xóm"
          onClick={() => actions.openConv(null)}
        >
          <Icon name="back" />
        </button>
        <ConvAvatar conv={conv} peer={peer} showStatus={isBuddy} windows={windows} />
        <div className="chat-title">
          <h2 className="ellipsis">{conv.name}</h2>
          <p className="ellipsis">{subtitle}</p>
        </div>
        {headerActions.length > 0 && (
          <>
            <div className="chat-actions">
              {headerActions.map((action) => (
                <button
                  key={action.key} type="button" className="button small"
                  ref={action.key === "members" ? membersButton : undefined}
                  aria-expanded={action.expanded} onClick={action.run}
                >
                  {action.key === "members" ? (
                    <>
                      <Icon name="people" size={16} /> {conv.members.length}
                      <span className="sr-only"> thành viên</span>
                    </>
                  ) : (
                    action.label
                  )}
                </button>
              ))}
            </div>
            <HeaderMenu actions={headerActions} buttonRef={menuButton} />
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
          <Composer
            me={state.me.username} conv={conv} actions={actions}
            online={state.connection === "online"}
          />
        </section>
        {showMembers && conv.kind !== "dm" && (
          <Members conv={conv} state={state} onClose={closeMembers} />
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

function HeaderMenu({ actions, buttonRef }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useDismiss(open, box, () => setOpen(false), buttonRef);

  const pick = (action) => {
    setOpen(false);
    // Đưa tiêu điểm về nút menu trước, để hộp thoại đóng lại thì trả về đúng chỗ.
    buttonRef.current.focus();
    action.run();
  };

  return (
    <div
      className="chat-menu" ref={box}
      onBlur={(event) => {
        // Tab ra khỏi menu thì đóng. Bấm chuột trên Safari không có relatedTarget.
        const next = event.relatedTarget;
        if (next && !box.current.contains(next)) setOpen(false);
      }}
    >
      <button
        type="button" className="button small" ref={buttonRef}
        aria-expanded={open} onClick={() => setOpen(!open)}
      >
        Tuỳ chọn
      </button>
      {open && (
        <ul>
          {actions.map((action) => (
            <li key={action.key}>
              <button type="button" aria-expanded={action.expanded} onClick={() => pick(action)}>
                {action.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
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

function Members({ conv, state, onClose }) {
  const buddies = new Set(state.buddies.map((b) => b.username));
  const close = useRef(null);
  // Ở điện thoại bảng này phủ lên khung chat nên đưa tiêu điểm vào nút đóng.
  useEffect(() => {
    if (matchMedia("(max-width: 760px)").matches) close.current.focus();
  }, []);
  return (
    <aside className="members" aria-label="Thành viên">
      <div className="members-head">
        <h3>Thành viên</h3>
        <button
          type="button" className="icon-button" ref={close}
          aria-label="Đóng danh sách thành viên" onClick={onClose}
        >
          <Icon name="close" size={16} />
        </button>
      </div>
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
  const buddies = new Set(state.buddies.map((b) => b.username));
  // Chỉ biết đèn của bạn bè và người cùng phòng.
  const lightFor = (name) => {
    const known = buddies.has(name) || (conv.kind === "room" && conv.members.includes(name));
    const status = state.people[name]?.status;
    return known && status ? lightOf(status) : "unknown";
  };
  const lastKey = last && (last.id ?? last.client_msg_id);

  const toBottom = () => {
    box.current.scrollTop = box.current.scrollHeight;
    setBehind(false);
  };

  const measure = () => {
    const { scrollHeight, scrollTop, clientHeight } = box.current;
    atBottom.current = scrollHeight - scrollTop - clientHeight < 60;
    if (atBottom.current) setBehind(false);
  };

  // Khung tin đổi chiều cao (dãy phố, bàn phím ảo, ô soạn, cỡ cửa sổ) mà đang ở
  // cuối thì vẫn ở cuối.
  const height = useRef(0);
  useLayoutEffect(() => {
    const observer = new ResizeObserver(() => {
      height.current = box.current.clientHeight;
      if (atBottom.current) toBottom();
      else measure();
    });
    height.current = box.current.clientHeight;
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);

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
    // Sự kiện cuộn đến lúc khung vừa đổi cỡ thì để ResizeObserver xử lý.
    if (box.current.clientHeight === height.current) measure();
  };

  const loadOlder = async () => {
    const before = box.current.scrollHeight;
    const load = actions.loadOlder(conv.id);
    anchor.current = before;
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
          const newDay = startsDay(previous, message);
          const next = items[i + 1];
          const mine = message.sender === state.me.username;
          return (
            <Fragment key={message.client_msg_id && message.sender === state.me.username
              ? message.client_msg_id : message.id}
            >
              {newDay && <p className="day">{formatDay(message.created_at)}</p>}
              <Message
                message={message}
                user={state.people[message.sender]}
                name={message.sender && nameOf(message.sender)}
                mine={mine}
                light={mine ? undefined : lightFor(message.sender)}
                first={newDay || startsGroup(previous, message)}
                last={!next || startsDay(message, next) || startsGroup(message, next)}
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

function startsDay(previous, message) {
  return !previous || formatDay(previous.created_at) !== formatDay(message.created_at);
}

function startsGroup(previous, message) {
  return (
    previous.kind !== "text" ||
    message.kind !== "text" ||
    previous.sender !== message.sender ||
    new Date(message.created_at) - new Date(previous.created_at) > GROUP_GAP
  );
}

function Message({ message, user, name, mine, light, first, last, showName, actions }) {
  const time = message.created_at && (
    <time dateTime={message.created_at}>{formatTime(message.created_at)}</time>
  );
  if (message.kind === "system") {
    return <p className="system">{message.text} {time}</p>;
  }
  if (message.kind === "buzz") {
    return (
      <p className="buzz-line">
        <i className="bell-dot" aria-hidden="true" />
        <strong>BUZZ!</strong> {mine ? "Bạn" : name} {time}
      </p>
    );
  }
  const pending = !message.id;
  const sentAt = `${formatDay(message.created_at)} ${formatTime(message.created_at)}`;
  // Giữa cụm thì giấu giờ, rê chuột hoặc chạm vào tin mới hiện.
  const tucked = !last && !pending;
  return (
    <div className={`message ${mine ? "mine" : ""} ${first ? "first" : ""}`}>
      {!mine &&
        (first ? (
          // Ẩn với trình đọc màn hình để không đọc trạng thái ở mỗi cụm.
          <span className="avatar small" aria-hidden="true">
            <MiniHouse
              username={user?.username ?? message.sender} color={user?.avatar_color} light={light}
            />
          </span>
        ) : (
          <span className="avatar-gap" />
        ))}
      <div className="message-main">
        {first && !mine && showName && <span className="sender">{name}</span>}
        <div
          className={`bubble ${tucked ? "tucked" : ""} ${pending ? "pending" : ""} ${message.error ? "failed" : ""}`}
          title={sentAt} tabIndex={-1}
        >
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
          <time dateTime={message.created_at} title={sentAt}>
            {pending && !message.error ? "Đang gửi" : formatTime(message.created_at)}
          </time>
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

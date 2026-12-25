import { useCallback, useEffect, useState } from "react";
import { formatWhen, preview, STATUS_LABEL } from "../format.js";
import { dmPeer, sortedConvs } from "../store.js";
import { ActionButton, Avatar, FormDialog, Icon, StatusDot } from "./ui.jsx";

export default function Sidebar({ state, actions }) {
  const [tab, setTab] = useState("chats");
  const unread = Object.values(state.convs).reduce((sum, c) => sum + c.unread, 0);
  const tabs = [
    ["chats", "Trò chuyện", "chat", unread],
    ["buddies", "Bạn bè", "people", state.incoming.length],
    ["rooms", "Phòng", "room", 0],
  ];
  const Panel = { chats: ChatList, buddies: BuddyList, rooms: RoomList }[tab];

  return (
    <aside className="sidebar">
      <MyCard me={state.me} actions={actions} />
      <nav className="tabs" aria-label="Khu vực">
        {tabs.map(([id, label, icon, count]) => (
          <button
            key={id} type="button" aria-current={tab === id ? "page" : undefined}
            onClick={() => setTab(id)}
          >
            <Icon name={icon} />
            {label}
            {count > 0 && <span className="badge">{count > 99 ? "99+" : count}</span>}
          </button>
        ))}
      </nav>
      <div className="panel">
        <Panel state={state} actions={actions} />
      </div>
    </aside>
  );
}

// --- Thẻ của mình -----------------------------------------------------------

function MyCard({ me, actions }) {
  const [editing, setEditing] = useState(false);
  const [muted, setMuted] = useState(() => localStorage.getItem("xomchat.muted") === "1");
  const toggleSound = () => {
    localStorage.setItem("xomchat.muted", muted ? "0" : "1");
    setMuted(!muted);
  };

  return (
    <header className="my-card">
      <Avatar user={me} />
      <div className="my-info">
        <strong>{me.display_name}</strong>
        <button type="button" className="status-msg" onClick={() => setEditing(true)}>
          {me.status_msg || "Bạn đang nghĩ gì?"}
        </button>
      </div>
      <button
        type="button" className="icon-button" onClick={toggleSound}
        aria-label={muted ? "Bật âm báo" : "Tắt âm báo"} title={muted ? "Bật âm báo" : "Tắt âm báo"}
      >
        <Icon name={muted ? "muted" : "sound"} />
      </button>
      <ActionButton
        className="icon-button" action={actions.logout} onError={actions.toast}
        aria-label="Đăng xuất" title="Đăng xuất"
      >
        <Icon name="exit" />
      </ActionButton>
      <label className="status-select">
        <StatusDot status={me.status} />
        <span className="sr-only">Trạng thái</span>
        <select
          value={me.status}
          onChange={(event) =>
            actions.setStatus(event.target.value).catch((e) => actions.toast(e.message))
          }
        >
          {["online", "away", "busy", "invisible"].map((s) => (
            <option key={s} value={s}>{STATUS_LABEL[s]}</option>
          ))}
          {me.status === "offline" && <option value="offline">Ngoại tuyến</option>}
        </select>
      </label>
      {editing && (
        <FormDialog
          title="Sửa hồ sơ" submitLabel="Lưu" onClose={() => setEditing(false)}
          onSubmit={(form) =>
            actions.updateMe({
              display_name: form.get("display_name"),
              status_msg: form.get("status_msg"),
            })
          }
        >
          <label>
            Tên hiển thị
            <input name="display_name" required maxLength={40} defaultValue={me.display_name} />
          </label>
          <label>
            Câu trạng thái
            <input name="status_msg" maxLength={100} defaultValue={me.status_msg} />
          </label>
        </FormDialog>
      )}
    </header>
  );
}

// --- Trò chuyện -------------------------------------------------------------

function ChatList({ state, actions }) {
  const [creating, setCreating] = useState(false);
  const convs = sortedConvs(state);
  const nameOf = (name) => state.people[name]?.display_name ?? name;

  return (
    <>
      <button type="button" className="button wide" onClick={() => setCreating(true)}>
        <Icon name="plus" size={18} /> Tạo nhóm
      </button>
      {convs.length === 0 && (
        <p className="hint">Chưa có cuộc trò chuyện nào. Kết bạn hoặc vào một phòng để bắt đầu.</p>
      )}
      <ul className="list">
        {convs.map((conv) => {
          const peerName = conv.kind === "dm" ? dmPeer(conv, state.me) : null;
          const isBuddy = state.buddies.some((b) => b.username === peerName);
          return (
            <li key={conv.id}>
              <button
                type="button" className="row"
                aria-current={conv.id === state.activeId ? "true" : undefined}
                onClick={() => actions.openConv(conv.id)}
              >
                <ConvAvatar conv={conv} peer={state.people[peerName]} showStatus={isBuddy} />
                <span className="row-text">
                  <span className="row-title">
                    <strong>{conv.name}</strong>
                    {conv.last_message && <time>{formatWhen(conv.last_message.created_at)}</time>}
                  </span>
                  <span className="row-sub">
                    <span className="ellipsis">
                      {preview(conv.last_message, state.me, nameOf, conv.kind)}
                    </span>
                    {conv.unread > 0 && (
                      <span className="badge" aria-label={`${conv.unread} tin chưa đọc`}>
                        {conv.unread > 99 ? "99+" : conv.unread}
                      </span>
                    )}
                  </span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {creating && (
        <FormDialog
          title="Tạo nhóm" submitLabel="Tạo nhóm" onClose={() => setCreating(false)}
          onSubmit={(form) => actions.createGroup(form.get("name"), form.getAll("member"))}
        >
          <label>
            Tên nhóm
            <input name="name" required maxLength={50} autoFocus />
          </label>
          <fieldset>
            <legend>Mời bạn bè</legend>
            {state.buddies.length === 0 && <p className="hint">Bạn chưa có bạn bè để mời.</p>}
            {state.buddies.map(({ username }) => (
              <label key={username} className="check">
                <input type="checkbox" name="member" value={username} />
                {nameOf(username)}
              </label>
            ))}
          </fieldset>
        </FormDialog>
      )}
    </>
  );
}

export function ConvAvatar({ conv, peer, showStatus }) {
  if (conv.kind === "dm") {
    return <Avatar user={peer} name={conv.name} status={showStatus ? peer?.status : undefined} />;
  }
  return (
    <span className="avatar place">
      <Icon name={conv.kind === "room" ? "room" : "people"} />
    </span>
  );
}

// --- Bạn bè -----------------------------------------------------------------

function BuddyList({ state, actions }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState(null);
  const { people } = state;

  const search = async (event) => {
    event.preventDefault();
    if (!query.trim()) return;
    try {
      setResults(await actions.api.searchUsers(query.trim()));
    } catch (error) {
      actions.toast(error.message);
    }
  };

  const groups = Object.groupBy(state.buddies, (b) => b.group_name);
  const isBuddy = (name) => state.buddies.some((b) => b.username === name);
  const byPresence = (a, b) =>
    (people[a.username].status === "offline") - (people[b.username].status === "offline") ||
    people[a.username].display_name.localeCompare(people[b.username].display_name, "vi");

  return (
    <>
      <form className="search" onSubmit={search} role="search">
        <input
          type="search" value={query} maxLength={40} aria-label="Tìm người để kết bạn"
          placeholder="Tìm theo tên để kết bạn"
          onChange={(event) => {
            setQuery(event.target.value);
            if (!event.target.value) setResults(null);
          }}
        />
        <button className="button">Tìm</button>
      </form>

      {results && (
        <Section title={`Kết quả (${results.length})`}>
          {results.length === 0 && <p className="hint">Không tìm thấy ai tên như vậy.</p>}
          {results.map((user) => (
            <PersonRow key={user.username} user={user}>
              {isBuddy(user.username) ? (
                <span className="muted">Bạn bè</span>
              ) : state.outgoing.includes(user.username) ? (
                <span className="muted">Đã mời</span>
              ) : (
                <ActionButton
                  className="button small primary" onError={actions.toast}
                  action={() => actions.requestBuddy(user.username)}
                >
                  Kết bạn
                </ActionButton>
              )}
            </PersonRow>
          ))}
        </Section>
      )}

      {state.incoming.length > 0 && (
        <Section title={`Lời mời kết bạn (${state.incoming.length})`}>
          {state.incoming.map((name) => (
            <PersonRow key={name} user={people[name]}>
              <ActionButton
                className="button small primary" onError={actions.toast}
                action={() => actions.acceptBuddy(name)}
              >
                Đồng ý
              </ActionButton>
              <ActionButton
                className="button small" onError={actions.toast}
                action={() => actions.declineBuddy(name)}
              >
                Từ chối
              </ActionButton>
            </PersonRow>
          ))}
        </Section>
      )}

      {Object.entries(groups).map(([name, members]) => {
        const online = members.filter((b) => people[b.username].status !== "offline").length;
        return (
          <Section key={name} title={`${name} (${online}/${members.length})`}>
            {members.sort(byPresence).map(({ username }) => (
              <li key={username}>
                <button
                  type="button"
                  className={`row ${people[username].status === "offline" ? "is-offline" : ""}`}
                  onClick={() =>
                    actions.openDm(username).catch((e) => actions.toast(e.message))
                  }
                >
                  <PersonText user={people[username]} status />
                </button>
              </li>
            ))}
          </Section>
        );
      })}
      {state.buddies.length === 0 && !results && (
        <p className="hint">Chưa có bạn bè. Tìm tên một người ở ô phía trên rồi gửi lời mời.</p>
      )}

      {state.outgoing.length > 0 && (
        <Section title={`Đang chờ đồng ý (${state.outgoing.length})`}>
          {state.outgoing.map((name) => (
            <PersonRow key={name} user={people[name]}>
              <ActionButton
                className="button small" onError={actions.toast}
                action={() => actions.removeBuddy(name)}
              >
                Thu hồi
              </ActionButton>
            </PersonRow>
          ))}
        </Section>
      )}
    </>
  );
}

function Section({ title, children }) {
  return (
    <details open className="section">
      <summary>{title}</summary>
      <ul className="list">{children}</ul>
    </details>
  );
}

function PersonText({ user, status }) {
  return (
    <>
      <Avatar user={user} status={status ? user.status : undefined} />
      <span className="row-text">
        <strong className="ellipsis">{user.display_name}</strong>
        <span className="row-sub ellipsis">{user.status_msg || `@${user.username}`}</span>
      </span>
    </>
  );
}

function PersonRow({ user, children }) {
  return (
    <li className="row static">
      <PersonText user={user} />
      <span className="row-actions">{children}</span>
    </li>
  );
}

// --- Phòng --------------------------------------------------------------------

function RoomList({ state, actions }) {
  const [rooms, setRooms] = useState(null);
  const [creating, setCreating] = useState(false);
  const { api, toast } = actions;

  const load = useCallback(
    () => api.rooms().then(setRooms, (error) => toast(error.message)),
    [api, toast],
  );
  // Có người vào hoặc rời một phòng mình tham gia thì đếm lại ngay.
  const joined = Object.values(state.convs)
    .filter((c) => c.kind === "room")
    .map((c) => `${c.id}:${c.members.length}`)
    .join();
  useEffect(() => {
    load();
    const timer = setInterval(load, 15_000); // số người trực tuyến không có sự kiện đẩy
    return () => clearInterval(timer);
  }, [load, joined]);

  const groups = Object.groupBy(rooms ?? [], (r) => r.category);
  const categories = Object.keys(groups);

  return (
    <>
      <button type="button" className="button wide" onClick={() => setCreating(true)}>
        <Icon name="plus" size={18} /> Tạo phòng
      </button>
      {!rooms && <p className="hint">Đang tải danh sách phòng…</p>}
      {categories.map((category) => (
        <Section key={category} title={category}>
          {groups[category].map((room) => (
            <li key={room.id}>
              <ActionButton
                className="row" onError={toast}
                aria-current={room.id === state.activeId ? "true" : undefined}
                action={() =>
                  state.convs[room.id] ? actions.openConv(room.id) : actions.joinRoom(room.id)
                }
              >
                <span className="avatar place"><Icon name="room" /></span>
                <span className="row-text">
                  <span className="row-title">
                    <strong>{room.name}</strong>
                    {state.convs[room.id] && <span className="muted">Đã vào</span>}
                  </span>
                  <span className="row-sub ellipsis">
                    {room.online_count} trực tuyến / {room.member_count} thành viên
                  </span>
                </span>
              </ActionButton>
            </li>
          ))}
        </Section>
      ))}
      {creating && (
        <FormDialog
          title="Tạo phòng" submitLabel="Tạo phòng" onClose={() => setCreating(false)}
          onSubmit={(form) =>
            actions.createRoom({
              name: form.get("name"),
              topic: form.get("topic"),
              category: form.get("category").trim() || "Chung",
            })
          }
        >
          <p className="hint">Phòng là công khai: ai trong xóm cũng thấy và vào được.</p>
          <label>
            Tên phòng
            <input name="name" required maxLength={50} autoFocus />
          </label>
          <label>
            Chủ đề
            <input name="topic" maxLength={200} />
          </label>
          <label>
            Danh mục
            <input name="category" maxLength={40} defaultValue="Chung" list="categories" />
            <datalist id="categories">
              {categories.map((c) => <option key={c} value={c} />)}
            </datalist>
          </label>
        </FormDialog>
      )}
    </>
  );
}

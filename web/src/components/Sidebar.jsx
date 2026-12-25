import { useEffect, useMemo, useRef, useState } from "react";
import { formatWhen, preview } from "../format.js";
import { dmPeer, sortedConvs } from "../store.js";
import { placeKind, streetItems } from "../street.js";
import { ConvAvatar, MiniPlace } from "./House.jsx";
import { ActionButton, Avatar, FormDialog, Icon } from "./ui.jsx";

/** `wide`: ba cột cạnh nhau; không thì ba tab, `tab` do App giữ. */
export default function Sidebar({
  state, actions, rooms, reloadRooms, wide, tab, onTab, searchFocus,
}) {
  const unread = Object.values(state.convs).reduce((sum, c) => sum + c.unread, 0);
  const sections = [
    {
      id: "chats", label: "Tin nhắn", heading: "Tin nhắn", count: unread,
      body: <ChatList state={state} actions={actions} rooms={rooms} />,
    },
    {
      id: "buddies", label: "Bạn bè", heading: "Bạn bè", count: state.incoming.length,
      body: <BuddyList state={state} actions={actions} searchFocus={searchFocus} />,
    },
    {
      id: "rooms", label: "Phòng", heading: "Phòng trong xóm", count: 0,
      body: (
        <RoomList state={state} actions={actions} rooms={rooms} reloadRooms={reloadRooms} />
      ),
    },
  ];

  // Hai bố cục dùng chung một cây để chữ đang gõ, kết quả tìm, hộp thoại đang mở
  // và chỗ cuộn không mất. Ở bố cục tab, khung không chọn chỉ bị ẩn (CSS).
  const current = sections.find((s) => s.id === tab) ?? sections[0];
  return (
    <aside className={wide ? "sidebar wide" : "sidebar"}>
      {!wide && (
        <nav className="tabs" aria-label="Khu vực">
          {sections.map(({ id, label, count }) => (
            <button
              key={id} type="button" aria-current={current.id === id ? "page" : undefined}
              onClick={() => onTab(id)}
            >
              {label}
              <Count value={count} />
            </button>
          ))}
        </nav>
      )}
      <div className={wide ? "columns" : "panes"}>
        {sections.map(({ id, heading, count, body }) => (
          <section
            key={id} aria-labelledby={wide ? `column-${id}` : undefined}
            className={wide ? "column" : `pane ${current.id === id ? "" : "off"}`}
          >
            {wide && (
              <h2 id={`column-${id}`}>
                {heading} <Count value={count} />
              </h2>
            )}
            <div className="panel" tabIndex={-1}>{body}</div>
          </section>
        ))}
      </div>
    </aside>
  );
}

function Count({ value }) {
  if (!value) return null;
  return <span className="badge">{value > 99 ? "99+" : value}</span>;
}

// --- Tin nhắn ---------------------------------------------------------------

function ChatList({ state, actions, rooms }) {
  const [creating, setCreating] = useState(false);
  const convs = sortedConvs(state);
  const nameOf = (name) => state.people[name]?.display_name ?? name;
  // Ô cửa của khu tập thể: lấy đúng như trên dãy phố.
  const windows = useMemo(
    () =>
      new Map(
        streetItems(state, rooms)
          .filter((item) => item.kind === "group")
          .map((item) => [item.convId, item.windows]),
      ),
    [state, rooms],
  );

  return (
    <>
      <button type="button" className="button wide" onClick={() => setCreating(true)}>
        <Icon name="plus" size={18} /> Tạo nhóm
      </button>
      {convs.length === 0 && (
        <p className="hint">Chưa có tin nhắn nào. Hãy kết bạn hoặc vào một phòng để bắt đầu.</p>
      )}
      <ul className="list">
        {convs.map((conv) => {
          const peerName = conv.kind === "dm" ? dmPeer(conv, state.me) : null;
          const peer = state.people[peerName];
          const isBuddy = state.buddies.some((b) => b.username === peerName);
          return (
            <li key={conv.id}>
              <button
                type="button"
                className={`row ${isBuddy && peer?.status === "offline" ? "is-offline" : ""}`}
                aria-current={conv.id === state.activeId ? "true" : undefined}
                onClick={() => actions.openConv(conv.id)}
              >
                <ConvAvatar
                  conv={conv} peer={peer} showStatus={isBuddy} windows={windows.get(conv.id)}
                />
                <strong className="row-name ellipsis">{conv.name}</strong>
                {conv.last_message && (
                  <time className="row-meta">{formatWhen(conv.last_message.created_at)}</time>
                )}
                <span className="row-sub ellipsis">
                  {preview(conv.last_message, state.me, nameOf, conv.kind)}
                </span>
                {conv.unread > 0 && (
                  <span className="badge row-count" aria-label={`${conv.unread} tin chưa đọc`}>
                    {conv.unread > 99 ? "99+" : conv.unread}
                  </span>
                )}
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

// --- Bạn bè -----------------------------------------------------------------

function BuddyList({ state, actions, searchFocus }) {
  const input = useRef(null);
  // searchFocus tăng mỗi lần bấm "Mời bạn"; lúc này khung đã được hiện.
  useEffect(() => {
    if (searchFocus) input.current.focus();
  }, [searchFocus]);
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
          ref={input} type="search" value={query} maxLength={40} aria-label="Tìm người để kết bạn"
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
      <strong className="row-name ellipsis">{user.display_name}</strong>
      <span className="row-sub ellipsis">{user.status_msg || `@${user.username}`}</span>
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

function presence({ online_count: online, member_count: members }) {
  if (online > 0) return `${online} người có mặt, ${members} thành viên`;
  return members > 0 ? `Không ai có mặt, ${members} thành viên` : "Chưa có ai";
}

function RoomList({ state, actions, rooms, reloadRooms }) {
  const [creating, setCreating] = useState(false);
  const { toast } = actions;

  const groups = Object.groupBy(rooms ?? [], (r) => r.category);
  const categories = Object.keys(groups);

  return (
    <>
      <button type="button" className="button wide" onClick={() => setCreating(true)}>
        <Icon name="plus" size={18} /> Tạo phòng
      </button>
      {!rooms && <p className="hint">Đang tải danh sách phòng…</p>}
      {rooms?.length === 0 && <p className="hint">Chưa có phòng nào. Hãy tạo phòng đầu tiên.</p>}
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
                <span className="avatar">
                  <MiniPlace
                    kind={placeKind(room.category)} light={room.online_count > 0 ? "on" : "off"}
                  />
                </span>
                <strong className="row-name ellipsis">{room.name}</strong>
                {state.convs[room.id] && <span className="row-meta">Đã vào</span>}
                <span className="row-sub row-span ellipsis">
                  {presence(room)}
                </span>
              </ActionButton>
            </li>
          ))}
        </Section>
      ))}
      {creating && (
        <FormDialog
          title="Tạo phòng" submitLabel="Tạo phòng" onClose={() => setCreating(false)}
          onSubmit={async (form) => {
            await actions.createRoom({
              name: form.get("name"),
              topic: form.get("topic"),
              category: form.get("category").trim() || "Chung",
            });
            reloadRooms();
          }}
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

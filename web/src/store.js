// Trạng thái của ứng dụng: một reducer thuần (không gọi mạng) nên dễ kiểm thử.
// Dữ liệu REST và sự kiện WebSocket đều đi qua đây.

export const PAGE_SIZE = 50;

export const initialState = {
  connection: "connecting", // connecting | online | offline
  loaded: false,
  me: null,
  people: {}, // username -> User (kho tra tên, màu, trạng thái)
  buddies: [], // [{ username, group_name }]
  incoming: [], // [username] lời mời đến
  outgoing: [], // [username] lời mời đã gửi
  convs: {}, // id -> Conversation + { order } (order lớn hơn thì đứng trên)
  threads: {}, // id -> { items: [Message], loaded, hasMore }
  typing: {}, // id hội thoại -> [username]
  activeId: null,
};

export function reducer(state, action) {
  switch (action.type) {
    case "connection":
      return { ...state, connection: action.value };
    case "me":
      return { ...state, me: action.user, people: addPeople(state, [action.user]) };
    case "people":
      return { ...state, people: addPeople(state, action.users) };

    case "buddies": {
      const { buddies, incoming, outgoing } = action.data;
      return {
        ...state,
        people: addPeople(state, [...buddies, ...incoming, ...outgoing]),
        buddies: buddies.map(pickBuddy),
        incoming: incoming.map((u) => u.username),
        outgoing: outgoing.map((u) => u.username),
      };
    }
    case "buddy.request": {
      const { username } = action.data.from;
      return {
        ...state,
        people: addPeople(state, [action.data.from]),
        incoming: [...without(state.incoming, username), username],
      };
    }
    case "buddy.update":
      return applyBuddy(state, action.data);
    case "presence.update": {
      const known = state.people[action.data.username];
      if (!known) return state;
      return { ...state, people: addPeople(state, [{ ...known, ...action.data }]) };
    }

    case "convs":
      return replaceConvs(state, action);
    case "conv.update":
      return upsertConv(state, action.data.conversation, action.reading);
    case "conv.removed":
      return removeConv(state, action.data.conv_id);
    case "open":
      return openConv(state, action.id);
    case "read":
      return patchConv(state, action.id, { unread: 0 });
    case "room.presence":
      return applyRoomPresence(state, action.data);

    case "history":
      return applyHistory(state, action);
    case "msg.new":
      return applyMessage(state, action.data.message, action.reading);
    case "pending":
      return patchThread(state, action.message.conv_id, (t) => ({
        ...t,
        items: [
          ...t.items.filter((m) => m.client_msg_id !== action.message.client_msg_id),
          action.message,
        ],
      }));
    case "failed":
      return patchThread(state, action.convId, (t) => ({
        ...t,
        items: t.items.map((m) =>
          !m.id && m.client_msg_id === action.clientMsgId
            ? { ...m, error: action.error }
            : m,
        ),
      }));
    case "discard":
      return patchThread(state, action.convId, (t) => ({
        ...t,
        items: t.items.filter((m) => m.id || m.client_msg_id !== action.clientMsgId),
      }));

    case "typing": {
      const { conv_id, username, is_typing } = action.data;
      const others = without(state.typing[conv_id] ?? [], username);
      return {
        ...state,
        typing: {
          ...state.typing,
          [conv_id]: is_typing ? [...others, username] : others,
        },
      };
    }
    default:
      return state; // sự kiện lạ (máy chủ mới hơn client): bỏ qua
  }
}

// --- Truy vấn --------------------------------------------------------------

export function sortedConvs(state) {
  return Object.values(state.convs).sort((a, b) => b.order - a.order);
}

/** Người còn lại trong tin nhắn riêng. */
export function dmPeer(conv, me) {
  return conv.members.find((name) => name !== me.username);
}

// --- Người dùng ------------------------------------------------------------

function without(list, value) {
  return list.filter((item) => item !== value);
}

function pickBuddy({ username, group_name }) {
  return { username, group_name };
}

function addPeople(state, users) {
  const people = { ...state.people };
  for (const user of users) people[user.username] = { ...people[user.username], ...user };
  return people;
}

function applyBuddy(state, { buddy, removed }) {
  const username = buddy?.username ?? removed;
  const rest = state.buddies.filter((b) => b.username !== username);
  return {
    ...state,
    people: buddy ? addPeople(state, [buddy]) : state.people,
    buddies: buddy ? [...rest, pickBuddy(buddy)] : rest,
    incoming: without(state.incoming, username),
    outgoing: without(state.outgoing, username),
  };
}

// --- Hội thoại -------------------------------------------------------------

function topOrder(state) {
  return Math.max(0, ...Object.values(state.convs).map((c) => c.order)) + 1;
}

/** Ghép bản mới từ máy chủ, không để `last_message` lùi về tin cũ hơn. */
function mergeConv(old, next, order, reading) {
  const oldId = old?.last_message?.id ?? 0;
  const nextId = next.last_message?.id ?? 0;
  return {
    ...next,
    last_message: oldId > nextId ? old.last_message : next.last_message,
    unread: reading === next.id ? 0 : next.unread,
    order,
  };
}

function replaceConvs(state, { list, reading }) {
  const convs = {};
  list.forEach((conv, i) => {
    convs[conv.id] = mergeConv(state.convs[conv.id], conv, list.length - i, reading);
  });
  return {
    ...state,
    convs,
    loaded: true,
    activeId: convs[state.activeId] ? state.activeId : null,
  };
}

function upsertConv(state, conv, reading) {
  const old = state.convs[conv.id];
  const order = old?.order ?? topOrder(state);
  return {
    ...state,
    convs: { ...state.convs, [conv.id]: mergeConv(old, conv, order, reading) },
  };
}

function patchConv(state, id, patch) {
  const conv = state.convs[id];
  if (!conv) return state;
  return { ...state, convs: { ...state.convs, [id]: { ...conv, ...patch } } };
}

function removeConv(state, id) {
  const { [id]: _conv, ...convs } = state.convs;
  const { [id]: _thread, ...threads } = state.threads;
  return {
    ...state,
    convs,
    threads,
    activeId: state.activeId === id ? null : state.activeId,
  };
}

function openConv(state, id) {
  if (id === null) return { ...state, activeId: null };
  const threads = state.threads[id]
    ? state.threads
    : { ...state.threads, [id]: { items: [], loaded: false, hasMore: false } };
  return { ...state, activeId: id, threads };
}

/** `joined=false` có thể là rời phòng hoặc chỉ mất kết nối, nên ở đây chỉ đổi
 * trạng thái; danh sách thành viên được tải lại khi có tin hệ thống. */
function applyRoomPresence(state, { conv_id, username, joined }) {
  const known = state.people[username];
  const people = known
    ? addPeople(state, [{ ...known, status: joined ? "online" : "offline" }])
    : state.people;
  const conv = state.convs[conv_id];
  if (!conv || !joined || conv.members.includes(username)) return { ...state, people };
  return patchConv({ ...state, people }, conv_id, {
    members: [...conv.members, username],
  });
}

// --- Tin nhắn --------------------------------------------------------------

function patchThread(state, id, update) {
  const thread = state.threads[id];
  if (!thread) return state;
  return { ...state, threads: { ...state.threads, [id]: update(thread) } };
}

/** Gộp tin thật vào danh sách: chống trùng theo `id`, thay tin tạm của chính
 * mình theo `client_msg_id`, tin tạm luôn nằm cuối. */
function mergeMessages(items, incoming, meName) {
  const real = new Map(items.filter((m) => m.id).map((m) => [m.id, m]));
  for (const message of incoming) real.set(message.id, message);
  const sent = new Set(
    incoming.filter((m) => m.sender === meName).map((m) => m.client_msg_id),
  );
  return [
    ...[...real.values()].sort((a, b) => a.id - b.id),
    ...items.filter((m) => !m.id && !sent.has(m.client_msg_id)),
  ];
}

function applyHistory(state, { convId, messages, older }) {
  return patchThread(state, convId, (thread) => {
    const ids = thread.items.filter((m) => m.id).map((m) => m.id);
    // Sau khi nối lại: nếu trang mới nhất không chạm tới tin đang có thì giữa
    // chúng còn tin bị lỡ, phải bỏ đoạn cũ để không hiện lịch sử thủng lỗ.
    const gap =
      !older && ids.length > 0 && messages.length > 0 &&
      messages.length >= PAGE_SIZE && messages[0].id > Math.max(...ids);
    const base = gap ? thread.items.filter((m) => !m.id) : thread.items;
    const reachesOlder = older || gap || !thread.loaded;
    return {
      items: mergeMessages(base, messages, state.me.username),
      loaded: true,
      hasMore: reachesOlder ? messages.length >= PAGE_SIZE : thread.hasMore,
    };
  });
}

function applyMessage(state, message, reading) {
  const id = message.conv_id;
  const mine = message.sender === state.me?.username;
  let next = patchThread(state, id, (thread) => ({
    ...thread,
    items: mergeMessages(thread.items, [message], state.me?.username),
  }));
  if (message.sender && next.typing[id]) {
    next = {
      ...next,
      typing: { ...next.typing, [id]: without(next.typing[id], message.sender) },
    };
  }
  const conv = next.convs[id];
  // ack và msg.new cùng mang một tin: chỉ tính lần đầu.
  if (!conv || message.id <= (conv.last_message?.id ?? 0)) return next;
  const counts = !mine && message.kind !== "system" && reading !== id;
  return patchConv(next, id, {
    last_message: message,
    unread: reading === id ? 0 : conv.unread + (counts ? 1 : 0),
    order: topOrder(next),
  });
}

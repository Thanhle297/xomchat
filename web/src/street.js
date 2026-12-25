// Tính toán thuần cho dãy phố: hình dáng nhà, danh sách nhà, bố cục, dây điện,
// đường đi của tin. Không JSX, không gọi mạng.
import { STATUS_LABEL } from "./format.js";
import { dmPeer } from "./store.js";

export const FLOOR = 36; // cao một tầng lầu
export const GROUND = 42; // tầng trệt
export const ROOF = 24; // phần mái

export const PLACE_SIZE = {
  tree: { width: 126, height: 138 },
  cafe: { width: 118, height: 96 },
  net: { width: 118, height: 96 },
  stage: { width: 118, height: 96 },
  school: { width: 118, height: 96 },
  kiosk: { width: 118, height: 96 },
};
export const BLOCK_SIZE = { width: 128, height: 128 };
export const LOT_SIZE = { width: 84, height: 60 }; // mảnh đất trống chờ bạn mới

const ROOFS = ["gable", "tank", "attic"];
const PLACES = {
  "chung": "tree",
  "địa phương": "cafe",
  "công nghệ": "net",
  "giải trí": "stage",
  "học tập": "school",
};
const MAX_WINDOWS = 6;
const WINDOW_RANK = { on: 0, unknown: 1, off: 2 };

/** Chuỗi số giả ngẫu nhiên cố định theo `text` (băm FNV-1a). */
function seeded(text) {
  let h = 2166136261;
  for (const char of text) h = Math.imul(h ^ char.charCodeAt(0), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h ^= h >>> 13;
    return (h >>> 0) / 2 ** 32;
  };
}

export function houseShape(username) {
  const next = seeded(username);
  const width = 62 + Math.floor(next() * 4) * 7;
  const floors = 1 + Math.floor(next() * 2);
  const roof = ROOFS[Math.floor(next() * ROOFS.length)];
  const balconies = Array.from({ length: floors }, (_, i) => (i + floors) % 2 === 1);
  return { width, floors, roof, windows: width > 74 ? 2 : 1, balconies };
}

export function houseSize(shape) {
  return { width: shape.width, height: ROOF + shape.floors * FLOOR + GROUND };
}

export function placeKind(category) {
  const key = (category ?? "").normalize("NFC").trim().replace(/\s+/g, " ").toLowerCase();
  return Object.hasOwn(PLACES, key) ? PLACES[key] : "kiosk";
}

export function lightOf(status) {
  if (status === "online") return "on";
  if (status === "away") return "porch";
  if (status === "busy") return "shut";
  return "off";
}

/** Tên trên bảng: tên gọi (từ cuối); ai trùng nhau thì lấy hai từ cuối. */
export function plateNames(users) {
  const rows = users.map(({ username, display_name }) => {
    const words = (display_name ?? "").trim().split(/\s+/).filter(Boolean);
    return { username, words: words.length ? words : [username] };
  });
  const keyOf = (row) => row.words.at(-1).normalize("NFC").toLowerCase();
  const count = new Map();
  for (const row of rows) count.set(keyOf(row), (count.get(keyOf(row)) ?? 0) + 1);
  return new Map(
    rows.map((row) => [
      row.username,
      row.words.slice(count.get(keyOf(row)) > 1 ? -2 : -1).join(" "),
    ]),
  );
}

// --- Danh sách nhà ----------------------------------------------------------

/** Mọi mục đều đủ các trường; trường không áp dụng là null. */
function makeItem(fields) {
  return {
    light: "off", unread: 0, convId: null, username: null, color: null,
    windows: null, place: null, online: null, status: null, typing: false,
    ...fields,
  };
}

const isTyping = (state, convId) => (state.typing[convId]?.length ?? 0) > 0;

function convFields(state, conv) {
  return {
    key: `c:${conv.id}`, label: conv.name, name: conv.name, convId: conv.id,
    unread: conv.unread, typing: isTyping(state, conv.id),
  };
}

function myHouse({ me }) {
  return makeItem({
    key: "me", kind: "me",
    label: me.status === "invisible" ? "Đang ẩn" : "Nhà mình",
    name: me.display_name, username: me.username, color: me.avatar_color,
    status: me.status, light: lightOf(me.status),
  });
}

/** Thứ tự chỉ theo nhóm bạn và username nên nhà không bao giờ đổi chỗ. */
function friendHouses(state, dms) {
  const buddies = [...state.buddies].sort(
    (a, b) =>
      a.group_name.localeCompare(b.group_name, "vi") ||
      (a.username < b.username ? -1 : a.username > b.username ? 1 : 0),
  );
  const people = buddies.map(({ username }) => ({
    display_name: username, status: "offline", ...state.people[username], username,
  }));
  const plates = plateNames(people);
  return people.map((person) => {
    const conv = dms.get(person.username);
    return makeItem({
      key: `u:${person.username}`, kind: "friend",
      label: plates.get(person.username), name: person.display_name,
      username: person.username, color: person.avatar_color ?? null,
      status: person.status, light: lightOf(person.status),
      convId: conv?.id ?? null, unread: conv?.unread ?? 0,
      typing: conv ? isTyping(state, conv.id) : false,
    });
  });
}

/** Ô cửa của một thành viên. Máy chủ chỉ báo trạng thái của mình và bạn bè. */
function windowOf(state, buddies, name) {
  const mine = name === state.me.username;
  if (!mine && !buddies.has(name)) return "unknown";
  const status = mine ? state.me.status : state.people[name]?.status;
  if (!status) return "unknown";
  return lightOf(status) === "off" ? "off" : "on";
}

function groupBlock(state, buddies, conv) {
  const windows = conv.members
    .map((name) => windowOf(state, buddies, name))
    .sort((a, b) => WINDOW_RANK[a] - WINDOW_RANK[b])
    .slice(0, MAX_WINDOWS);
  return makeItem({
    ...convFields(state, conv), kind: "group", windows,
    light: windows.includes("on") ? "on" : "off",
  });
}

function roomPlace(state, rooms, conv) {
  const online = rooms?.find((room) => room.id === conv.id)?.online_count ?? null;
  // Chưa có số đếm thì đoán theo những thành viên đang được biết là có mặt.
  const someone = () =>
    conv.members.some(
      (name) =>
        name !== state.me.username && lightOf(state.people[name]?.status) !== "off",
    );
  const lit = online === null ? someone() : online > 0;
  return makeItem({
    ...convFields(state, conv), kind: "room", place: placeKind(conv.category),
    online, light: lit ? "on" : "off",
  });
}

/** Nhà mình, bạn bè, nhóm, phòng đã vào. `rooms` là null khi chưa tải. */
export function streetItems(state, rooms) {
  if (!state.me) return [];
  const convs = Object.values(state.convs).sort((a, b) => a.id - b.id);
  const dms = new Map(
    convs.filter((c) => c.kind === "dm").map((c) => [dmPeer(c, state.me), c]),
  );
  const buddies = new Set(state.buddies.map((b) => b.username));
  return [
    myHouse(state),
    ...friendHouses(state, dms),
    ...convs.filter((c) => c.kind === "group").map((c) => groupBlock(state, buddies, c)),
    ...convs.filter((c) => c.kind === "room").map((c) => roomPlace(state, rooms, c)),
  ];
}

// --- Bố cục và dây điện -----------------------------------------------------

function sizeOf(item) {
  if (item.kind === "lot") return LOT_SIZE;
  if (item.kind === "group") return BLOCK_SIZE;
  if (item.kind === "room") return PLACE_SIZE[item.place];
  return houseSize(houseShape(item.username));
}

/** Vị trí các cột điện, đủ để dây phủ hết bề ngang `width`. */
export function poleXs(width, scale) {
  const step = 300 * Math.sqrt(scale) || 300;
  const poles = [8, 8 + step];
  while (poles.at(-1) < width) poles.push(poles.at(-1) + step);
  return poles;
}

/**
 * Xếp nhà từ trái sang phải; `x` là tâm nhà, đơn vị px sau khi nhân `scale`.
 * `minWidth` là số px, hoặc hàm (item) => px khi mỗi ô cần bề ngang riêng.
 */
export function layout(items, scale, { gap = 3, padding = 24, minWidth = 0 } = {}) {
  let left = padding;
  const placed = items.map((item) => {
    const size = sizeOf(item);
    const least = typeof minWidth === "function" ? minWidth(item) : minWidth;
    const width = Math.max(size.width * scale, least);
    const x = left + width / 2;
    left += width + gap;
    return { key: item.key, x, width, height: size.height * scale };
  });
  const width = (placed.length ? left - gap : left) + padding;
  return { width, items: placed, poles: poleXs(width, scale) };
}

/** Độ cao của dây tại `x`: võng hình parabol giữa hai cột. */
export function wireY(x, poles, scale) {
  const top = 9 + 12 * scale;
  if (poles.length < 2) return top;
  let i = 0;
  while (i < poles.length - 2 && x > poles[i + 1]) i++;
  const t = Math.min(1, Math.max(0, (x - poles[i]) / (poles[i + 1] - poles[i])));
  return top + 4 * 13 * scale * t * (1 - t);
}

// --- Tín hiệu trên dây ------------------------------------------------------

/**
 * Biến tin nhắn thành tín hiệu cho dãy phố. Một tin tới bằng cả ack lẫn
 * msg.new nên chỉ phát lần đầu (nhớ `limit` id gần nhất). Tin hệ thống bỏ qua.
 */
export function createSignalGate(limit = 200) {
  const seen = new Set();
  let seq = 0;
  return (message) => {
    const { id, kind, conv_id: convId, sender, text } = message;
    if (kind !== "text" && kind !== "buzz") return null;
    if (seen.has(id)) return null;
    seen.add(id);
    if (seen.size > limit) seen.delete(seen.values().next().value);
    seq += 1;
    return { seq, kind: kind === "buzz" ? "buzz" : "message", convId, sender, text };
  };
}

/** Hai đầu (key của nhà) mà đốm sáng chạy qua; null nếu không vẽ được. */
export function signalRoute(signal, state) {
  const conv = state.convs[signal.convId];
  if (!conv || !state.me) return null;
  let other = `c:${conv.id}`;
  if (conv.kind === "dm") {
    const peer = dmPeer(conv, state.me);
    if (!state.buddies.some((b) => b.username === peer)) return null;
    other = `u:${peer}`;
  }
  return signal.sender === state.me.username
    ? { from: "me", to: other }
    : { from: other, to: "me" };
}

// --- Cỡ dãy phố ở đầu xóm --------------------------------------------------

export const wideHeight = (scale) => Math.round(142 * scale + 52);
const HEIGHT_SHARE = 0.31; // phần chiều cao cửa sổ tối đa dành cho dãy phố
const HEIGHT_LEAST = 103;

/** Tỉ lệ nhà theo cỡ cửa sổ; cửa sổ thấp thì thu nhỏ quá 0.8 để giữ chỗ bên dưới. */
export function wideScaleFor(width, height) {
  // Điện thoại luôn dùng cỡ nhỏ nhất để dành chỗ cho danh sách.
  const scale = width <= 760 ? 0.8 : Math.max(0.8, Math.min(1.35, height / 680));
  const most = Math.max(HEIGHT_LEAST, Math.floor(height * HEIGHT_SHARE));
  return wideHeight(scale) <= most ? scale : (most - 52) / 142;
}

// --- Lên đèn lần lượt --------------------------------------------------------

export const WAKE_START = 80; // chờ trước nhà đầu tiên
export const WAKE_SPREAD = 600; // từ nhà đầu tới nhà cuối
export const WAKE_FADE = 400; // bằng thời gian chuyển màu trong CSS

/** Khoảng cách giữa hai nhà sáng đèn kế tiếp, khi có `count` nhà. */
export const wakeStep = (count) => Math.min(90, WAKE_SPREAD / Math.max(1, count - 1));

// --- Tên đọc được ------------------------------------------------------------

const fold = (text) => (text ?? "").normalize("NFC").toLowerCase();

/** aria-label của một nhà. `present`: số người có mặt trong nhóm. */
export function houseLabel(item, present = 0) {
  if (item.kind === "lot") return "Mời bạn về xóm";
  const status = item.status === "invisible" ? "đang ẩn" : STATUS_LABEL[item.status];
  const spoken = (status ?? STATUS_LABEL.offline).toLowerCase();
  if (item.kind === "me") {
    // Chữ trên bảng đứng đầu để người điều khiển bằng giọng nói gọi được.
    const parts = [item.label, item.name];
    if (item.status !== "invisible") parts.push(spoken);
    parts.push("mở hồ sơ");
    return parts.join(", ");
  }
  const parts = fold(item.name).includes(fold(item.label)) ? [item.name] : [item.label, item.name];
  if (item.kind === "group") {
    parts.push(`nhóm, ${present} người có mặt`);
  } else if (item.kind === "room") {
    const someone = item.light === "off" ? "chưa có ai" : "đang có người";
    parts.push(item.online === null ? `phòng, ${someone}` : `phòng, ${item.online} người có mặt`);
  } else {
    parts.push(spoken);
  }
  if (item.unread > 0) parts.push(`${item.unread} tin chưa đọc`);
  if (item.typing) parts.push("đang gõ");
  return parts.join(", ");
}

// --- Lời thoại ---------------------------------------------------------------

const TALK_LEAST = 90; // bong bóng chữ không thu hẹp hơn mức này
const TALK_GAP = 4;
const TALK_REACH = 48; // bong bóng cách nhà xa hơn thì không biết của ai

/** Tối đa `max` lời thoại: tin có chữ trước ba chấm, cùng loại giữ thứ tự vào. */
export function pickTalks(talks, max = 3) {
  return [
    ...talks.filter((t) => t.text !== null),
    ...talks.filter((t) => t.text === null),
  ].slice(0, max);
}

/**
 * Xếp lời thoại (đã theo thứ tự ưu tiên) vào hai hàng, không cái nào đè lên
 * nhau hay lên các vùng `blocks` ({ left, right, row? }: nút nổi trên cảnh).
 * Cái không còn chỗ thì bỏ. Nhà đang thấy trên màn hình (từ `from`, rộng `view`)
 * thì lời thoại cũng nằm trọn trong màn hình.
 */
export function placeTalks(talks, { rowWidth, from = 0, view = rowWidth, blocks = [] }) {
  const placed = [];
  for (const talk of talks) {
    const seen = talk.x >= from && talk.x <= from + view;
    const low = seen ? from + TALK_GAP : TALK_GAP;
    const high = (seen ? Math.min(from + view, rowWidth) : rowWidth) - TALK_GAP;
    const least = talk.text === null ? talk.width : Math.min(TALK_LEAST, talk.width);
    // Nhà nằm khuất dưới một nút thì bong bóng được đứng xa hơn đúng bằng phần khuất.
    const reach = TALK_REACH + Math.max(0, ...blocks
      .filter((b) => talk.x >= b.left && talk.x <= b.right)
      .map((b) => Math.min(talk.x - b.left, b.right - talk.x)));
    let best = null;
    for (const row of [0, 1]) {
      const taken = [
        ...blocks.filter((b) => b.row === undefined || b.row === row),
        ...placed
          .filter((p) => p.row === row)
          .map((p) => ({ left: p.left - TALK_GAP, right: p.left + p.width + TALK_GAP })),
      ].sort((a, b) => a.left - b.left);
      let start = low;
      for (const block of [...taken, { left: high, right: high }]) {
        const end = Math.min(high, block.left);
        const width = Math.min(talk.width, end - start);
        if (width >= least) {
          const left = Math.min(Math.max(start, talk.x - 22), end - width);
          const away = Math.max(0, left - talk.x, talk.x - left - width);
          const cost = Math.abs(left - (talk.x - 22)) + (talk.width - width) + row * 20;
          if (away <= reach && (!best || cost < best.cost)) best = { left, width, row, cost };
        }
        start = Math.max(start, block.right);
      }
    }
    if (best) placed.push({ ...talk, left: best.left, width: best.width, row: best.row });
  }
  return placed;
}

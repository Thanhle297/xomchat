// Hàm định dạng thuần: thời gian, chữ cái đại diện, biểu tượng cảm xúc, liên kết.

export const STATUS_LABEL = {
  online: "Trực tuyến",
  away: "Vắng mặt",
  busy: "Đang bận",
  invisible: "Ẩn",
  offline: "Ngoại tuyến",
};

const timeFormat = new Intl.DateTimeFormat("vi-VN", {
  hour: "2-digit",
  minute: "2-digit",
});
const dateFormat = new Intl.DateTimeFormat("vi-VN", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
});

export const formatTime = (iso) => timeFormat.format(new Date(iso));

export function formatDay(iso, now = new Date()) {
  const date = new Date(iso);
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (date.toDateString() === now.toDateString()) return "Hôm nay";
  if (date.toDateString() === yesterday.toDateString()) return "Hôm qua";
  return dateFormat.format(date);
}

/** Danh sách hội thoại: hôm nay hiện giờ, ngày khác hiện ngày. */
export function formatWhen(iso, now = new Date()) {
  const day = formatDay(iso, now);
  return day === "Hôm nay" ? formatTime(iso) : day;
}

/** Tên tiếng Việt đứng cuối: "Nguyễn An" -> "A". */
export function initial(name) {
  const word = name.trim().split(/\s+/).at(-1) ?? "";
  return ([...word][0] ?? "?").toUpperCase();
}

/** Chữ đen hay trắng dễ đọc hơn trên nền `hex` (độ chói theo WCAG). */
export function textOn(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return luminance > 0.179 ? "#10201f" : "#ffffff";
}

const EMOTICONS = {
  ":)": "🙂", ":-)": "🙂", ":D": "😄", ":-D": "😄", ";)": "😉", ";-)": "😉",
  ":(": "🙁", ":-(": "🙁", ":((": "😭", ":P": "😛", ":p": "😛", ":O": "😮",
  ":o": "😮", ":*": "😘", "<3": "❤️", ":|": "😐", "B-)": "😎", "=))": "🤣",
};

/** Tách nội dung thành mảnh chữ và liên kết. Chỉ đổi biểu tượng đứng riêng
 * thành một từ để không làm hỏng mã nguồn hay địa chỉ web. */
export function parseText(text) {
  const parts = [];
  const push = (value) => {
    const last = parts.at(-1);
    if (last?.type === "text") last.value += value;
    else parts.push({ type: "text", value });
  };
  for (const token of text.split(/(\s+)/)) {
    if (/^https?:\/\/[^\s]+$/i.test(token)) {
      const url = token.replace(/[.,;:!?)\]}'"]+$/, "");
      parts.push({ type: "link", value: url });
      if (url.length < token.length) push(token.slice(url.length));
    } else if (token) {
      push(Object.hasOwn(EMOTICONS, token) ? EMOTICONS[token] : token);
    }
  }
  return parts;
}

/** Dòng xem trước trong danh sách hội thoại. */
export function preview(message, me, nameOf, kind) {
  if (!message) return "Chưa có tin nhắn";
  if (message.kind === "system") return message.text;
  const mine = message.sender === me.username;
  if (message.kind === "buzz") return mine ? "Bạn đã BUZZ" : "Đã BUZZ bạn!";
  const who = mine ? "Bạn: " : kind === "dm" ? "" : `${nameOf(message.sender)}: `;
  return who + message.text;
}

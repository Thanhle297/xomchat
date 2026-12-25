// Kết nối WebSocket tới /ws (docs/PROTOCOL.md, mục 4): ghép ack với lệnh theo
// `id`, tự nối lại khi rớt mạng, ping định kỳ để phát hiện kết nối đã chết.

export const CLOSE_UNAUTHORIZED = 4401;
const ACK_TIMEOUT = 10_000;
const PING_EVERY = 25_000;
const MAX_BACKOFF = 15_000;

export class ChatSocket {
  /**
   * @param {object} options
   * @param {() => string} options.url gọi lại ở mỗi lần nối (trạng thái ẩn có thể đổi)
   * @param {(type: string, data: object) => void} options.onEvent
   * @param {(state: "connecting" | "online" | "offline") => void} options.onState
   * @param {() => void} options.onUnauthorized token sai, hết hạn hoặc đã đăng xuất
   */
  constructor({ url, onEvent, onState, onUnauthorized }) {
    Object.assign(this, { url, onEvent, onState, onUnauthorized });
    this.waiting = new Map(); // id lệnh -> { resolve, reject, timer }
    this.nextId = 1;
    this.attempts = 0;
    this.stopped = false;
  }

  connect() {
    this.onState("connecting");
    const ws = new WebSocket(this.url());
    this.ws = ws;
    ws.onopen = () => {
      this.attempts = 0;
      this.pingTimer = setInterval(() => {
        this.request("ping").catch(() => ws.close());
      }, PING_EVERY);
      this.onState("online");
    };
    ws.onmessage = (event) => this.receive(JSON.parse(event.data));
    ws.onclose = (event) => {
      clearInterval(this.pingTimer);
      this.rejectAll("Mất kết nối với máy chủ.");
      if (this.stopped) return;
      if (event.code === CLOSE_UNAUTHORIZED) {
        this.stopped = true;
        this.onUnauthorized();
        return;
      }
      this.onState("offline");
      // Chờ lâu dần (1, 2, 4... 15 giây), thêm phần ngẫu nhiên để khi máy chủ
      // khởi động lại các client không ùa vào cùng một lúc.
      const delay = Math.min(1000 * 2 ** this.attempts++, MAX_BACKOFF);
      this.retryTimer = setTimeout(
        () => this.connect(),
        delay * (0.5 + Math.random() / 2),
      );
    };
  }

  receive(frame) {
    if (frame.type !== "ack" && frame.type !== "error") {
      this.onEvent(frame.type, frame.data);
      return;
    }
    const pending = this.waiting.get(frame.id);
    if (!pending) return;
    clearTimeout(pending.timer);
    this.waiting.delete(frame.id);
    if (frame.type === "ack") {
      pending.resolve(frame.data);
    } else {
      pending.reject(Object.assign(new Error(frame.message), { code: frame.code }));
    }
  }

  /** Gửi một lệnh; Promise hoàn tất khi máy chủ trả ack. */
  request(type, data = {}) {
    if (this.ws?.readyState !== 1) {
      return Promise.reject(new Error("Đang mất kết nối với máy chủ."));
    }
    const id = `r-${this.nextId++}`;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.waiting.delete(id);
        reject(new Error("Máy chủ không phản hồi."));
      }, ACK_TIMEOUT);
      this.waiting.set(id, { resolve, reject, timer });
      this.ws.send(JSON.stringify({ type, id, data }));
    });
  }

  rejectAll(message) {
    for (const { reject, timer } of this.waiting.values()) {
      clearTimeout(timer);
      reject(new Error(message));
    }
    this.waiting.clear();
  }

  stop() {
    this.stopped = true;
    clearTimeout(this.retryTimer);
    clearInterval(this.pingTimer);
    this.rejectAll("Đã ngắt kết nối.");
    this.ws?.close();
  }
}

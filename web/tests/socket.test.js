import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ChatSocket } from "../src/socket.js";

let sockets;
class FakeWebSocket {
  constructor(url) {
    this.url = url;
    this.readyState = 0;
    this.sent = [];
    sockets.push(this);
  }
  open() { this.readyState = 1; this.onopen(); }
  send(text) { this.sent.push(JSON.parse(text)); }
  push(frame) { this.onmessage({ data: JSON.stringify(frame) }); }
  close(code = 1000) { this.readyState = 3; this.onclose({ code }); }
}

const make = () => {
  const handlers = {
    url: () => "ws://x/ws", onEvent: vi.fn(), onState: vi.fn(), onUnauthorized: vi.fn(),
  };
  const socket = new ChatSocket(handlers);
  socket.connect();
  sockets[0].open();
  return { socket, handlers };
};

beforeEach(() => {
  sockets = [];
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", FakeWebSocket);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("ghép ack và error đúng lệnh dù trả về lệch thứ tự", async () => {
  const { socket } = make();
  const first = socket.request("ping");
  const second = socket.request("buzz", { conv_id: 1 });
  const failed = expect(second).rejects.toMatchObject({ code: "rate_limited" });
  const [a, b] = sockets[0].sent;
  sockets[0].push({ type: "error", id: b.id, code: "rate_limited", message: "chậm" });
  sockets[0].push({ type: "ack", id: a.id, data: { ts: 1 } });
  await failed;
  await expect(first).resolves.toEqual({ ts: 1 });
});

it("rớt mạng: báo lỗi lệnh đang chờ rồi tự nối lại", async () => {
  const { socket, handlers } = make();
  const waiting = expect(socket.request("ping")).rejects.toThrow("Mất kết nối");
  sockets[0].close(1006);
  await waiting;
  expect(handlers.onState).toHaveBeenLastCalledWith("offline");
  vi.advanceTimersByTime(1000);
  expect(sockets).toHaveLength(2);
});

it("mã 4401: báo hết phiên và không nối lại", () => {
  const { handlers } = make();
  sockets[0].close(4401);
  vi.advanceTimersByTime(60_000);
  expect(handlers.onUnauthorized).toHaveBeenCalledOnce();
  expect(sockets).toHaveLength(1);
});

it("ping không được trả lời thì coi như kết nối đã chết", async () => {
  make();
  await vi.advanceTimersByTimeAsync(25_000 + 10_000 + 1000);
  expect(sockets.length).toBeGreaterThan(1);
});

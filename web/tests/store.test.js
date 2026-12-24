import { describe, expect, it } from "vitest";
import { initialState, PAGE_SIZE, reducer, sortedConvs } from "../src/store.js";

const user = (username, extra = {}) => ({
  username, display_name: username.toUpperCase(), status: "online",
  status_msg: "", avatar_color: "#2a9d8f", ...extra,
});
const msg = (id, sender = "binh", extra = {}) => ({
  id, conv_id: 1, sender, kind: "text", text: `tin ${id}`,
  created_at: "2026-03-01T08:15:30Z", client_msg_id: null, ...extra,
});
const conv = (id, extra = {}) => ({
  id, kind: "dm", name: "Bình", topic: "", category: "",
  members: ["an", "binh"], last_message: null, unread: 0, ...extra,
});
const run = (state, ...actions) => actions.reduce(reducer, state);
const base = run(
  initialState,
  { type: "me", user: user("an") },
  { type: "convs", list: [conv(1), conv(2)], reading: null },
  { type: "open", id: 1 },
  { type: "history", convId: 1, messages: [] },
);
const incoming = (message, reading = null) => ({
  type: "msg.new", data: { message }, reading,
});
const pending = {
  conv_id: 1, sender: "an", kind: "text", text: "chào",
  created_at: "2026-03-01T08:15:30Z", client_msg_id: "c-1",
};

describe("tin nhắn", () => {
  it("thay tin tạm bằng tin thật, ack và msg.new không tạo tin trùng", () => {
    const real = msg(10, "an", { client_msg_id: "c-1" });
    const state = run(
      base, { type: "pending", message: pending }, incoming(real), incoming(real),
    );
    expect(state.threads[1].items).toEqual([real]);
    expect(state.convs[1].unread).toBe(0);
  });

  it("client_msg_id của người khác không xoá tin tạm của mình", () => {
    const state = run(
      base, { type: "pending", message: pending },
      incoming(msg(10, "binh", { client_msg_id: "c-1" })),
    );
    expect(state.threads[1].items).toHaveLength(2);
  });

  it("ack lỗi đến sau msg.new không đánh dấu hỏng tin đã gửi được", () => {
    const state = run(
      base, { type: "pending", message: pending },
      incoming(msg(10, "an", { client_msg_id: "c-1" })),
      { type: "failed", convId: 1, clientMsgId: "c-1", error: "x" },
    );
    expect(state.threads[1].items[0].error).toBeUndefined();
  });

  it("đếm chưa đọc một lần, bỏ qua tin hệ thống và hội thoại đang xem", () => {
    let state = run(base, incoming(msg(10)), incoming(msg(10)));
    expect(state.convs[1].unread).toBe(1);
    state = run(state, incoming(msg(11, null, { kind: "system" })));
    expect(state.convs[1].unread).toBe(1);
    state = run(state, incoming(msg(12), 1));
    expect(state.convs[1].unread).toBe(0);
  });

  it("tin mới đẩy hội thoại lên đầu", () => {
    const state = run(base, incoming(msg(10, "binh", { conv_id: 2 })));
    expect(sortedConvs(state).map((c) => c.id)).toEqual([2, 1]);
  });
});

describe("lịch sử", () => {
  const page = (from) => Array.from({ length: PAGE_SIZE }, (_, i) => msg(from + i));

  it("trang cũ nối vào đầu, trang thiếu nghĩa là đã hết", () => {
    const state = run(
      base,
      { type: "history", convId: 1, messages: page(100), older: true },
      { type: "history", convId: 1, messages: [msg(98), msg(99)], older: true },
    );
    expect(state.threads[1].items[0].id).toBe(98);
    expect(state.threads[1].hasMore).toBe(false);
  });

  it("nối lại sau khi lỡ quá một trang thì bỏ đoạn cũ, giữ tin chưa gửi", () => {
    const state = run(
      base, incoming(msg(10)), { type: "pending", message: pending },
      { type: "history", convId: 1, messages: page(100) },
    );
    const { items, hasMore } = state.threads[1];
    expect(items[0].id).toBe(100);
    expect(items.at(-1).client_msg_id).toBe("c-1");
    expect(hasMore).toBe(true);
  });

  it("nối lại mà không lỡ tin thì giữ nguyên phần đã tải", () => {
    const state = run(
      base,
      { type: "history", convId: 1, messages: page(100), older: true },
      { type: "history", convId: 1, messages: page(101) },
    );
    expect(state.threads[1].items).toHaveLength(PAGE_SIZE + 1);
  });
});

describe("hội thoại và bạn bè", () => {
  it("danh sách tải chậm không làm tin cuối lùi lại", () => {
    const state = run(base, incoming(msg(10)), {
      type: "convs", list: [conv(1, { last_message: msg(9) })], reading: null,
    });
    expect(state.convs[1].last_message.id).toBe(10);
  });

  it("rời hội thoại đang mở thì đóng cửa sổ", () => {
    const state = run(base, { type: "conv.removed", data: { conv_id: 1 } });
    expect(state.activeId).toBeNull();
    expect(state.convs[1]).toBeUndefined();
  });

  it("chấp nhận lời mời chuyển người đó sang danh sách bạn", () => {
    const state = run(
      base,
      { type: "buddy.request", data: { from: user("chi") } },
      { type: "buddy.update", data: { buddy: user("chi", { group_name: "Bạn bè" }) } },
    );
    expect(state.incoming).toEqual([]);
    expect(state.buddies).toEqual([{ username: "chi", group_name: "Bạn bè" }]);
  });

  it("bỏ qua sự kiện không biết", () => {
    expect(reducer(base, { type: "la", data: {} })).toBe(base);
  });
});

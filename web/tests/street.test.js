import { describe, expect, it } from "vitest";
import { initialState, reducer } from "../src/store.js";
import {
  createSignalGate, houseLabel, houseShape, houseSize, layout, lightOf, LOT_SIZE, pickTalks,
  placeKind, placeTalks, plateNames, signalRoute, streetItems, WAKE_FADE, WAKE_START, wakeStep,
  wideHeight, wideScaleFor, wireY,
} from "../src/street.js";

const user = (username, extra = {}) => ({
  username, display_name: username.toUpperCase(), status: "online",
  status_msg: "", avatar_color: "#2a9d8f", ...extra,
});
const conv = (id, kind, members, extra = {}) => ({
  id, kind, name: `hội thoại ${id}`, topic: "", category: "",
  members, last_message: null, unread: 0, ...extra,
});
const run = (state, ...actions) => actions.reduce(reducer, state);
const friend = (username, group_name = "Bạn bè", extra = {}) => ({
  ...user(username, extra), group_name,
});
const world = ({ me = {}, buddies = [], convs = [], people = [] } = {}) =>
  run(
    initialState,
    { type: "me", user: user("an", me) },
    { type: "buddies", data: { buddies, incoming: [], outgoing: [] } },
    { type: "people", users: people },
    { type: "convs", list: convs, reading: null },
  );
const item = (state, key, rooms = null) =>
  streetItems(state, rooms).find((i) => i.key === key);
const keys = (state) => streetItems(state, null).map((i) => i.key);

describe("hình dáng và tên", () => {
  it("hình nhà cố định theo username và nằm trong tập giá trị", () => {
    for (let i = 0; i < 200; i++) {
      const shape = houseShape(`user${i}`);
      expect(houseShape(`user${i}`)).toEqual(shape);
      expect([62, 69, 76, 83]).toContain(shape.width);
      expect([1, 2]).toContain(shape.floors);
      expect(["gable", "tank", "attic"]).toContain(shape.roof);
      expect(shape.windows).toBe(shape.width > 74 ? 2 : 1);
      expect(shape.balconies).toHaveLength(shape.floors);
      expect(houseSize(shape).height).toBe(24 + shape.floors * 36 + 42);
    }
  });

  it("danh mục phòng và đèn theo trạng thái", () => {
    expect(placeKind("  công   NGHỆ ")).toBe("net");
    expect(placeKind("Chung")).toBe("tree");
    expect(placeKind("Nấu ăn")).toBe("kiosk");
    expect(placeKind("constructor")).toBe("kiosk");
    expect(["online", "away", "busy", "offline", "invisible", undefined].map(lightOf))
      .toEqual(["on", "porch", "shut", "off", "off", "off"]);
  });

  it("trùng tên gọi thì lấy hai từ cuối", () => {
    const names = plateNames([
      { username: "a", display_name: "Nguyễn Thu Trang" },
      { username: "b", display_name: "Lê Minh trang" },
      { username: "c", display_name: "Đức" },
      { username: "d", display_name: "Phạm Ngọc Lan" },
      { username: "e", display_name: "Phạm Thu Trang" },
    ]);
    expect([...names.values()]).toEqual(
      ["Thu Trang", "Minh trang", "Đức", "Lan", "Thu Trang"],
    );
  });
});

describe("dãy nhà", () => {
  const buddies = [friend("chi", "B"), friend("binh", "B"), friend("dung", "A")];

  it("thứ tự không đổi khi trạng thái hoặc tên hiển thị đổi", () => {
    const state = world({
      buddies,
      convs: [
        conv(5, "room", ["an"]), conv(4, "group", ["an"]), conv(3, "group", ["an"]),
      ],
    });
    const before = keys(state);
    expect(before).toEqual(["me", "u:dung", "u:binh", "u:chi", "c:3", "c:4", "c:5"]);
    const after = run(state, {
      type: "presence.update",
      data: { username: "binh", status: "offline", display_name: "Zzz" },
    });
    expect(keys(after)).toEqual(before);
    expect(item(after, "u:binh").light).toBe("off");
  });

  it("bạn chưa có hội thoại, và bạn đã có tin chưa đọc", () => {
    const state = run(
      world({ buddies, convs: [conv(1, "dm", ["an", "chi"], { unread: 2 })] }),
      { type: "typing", data: { conv_id: 1, username: "chi", is_typing: true } },
    );
    expect(item(state, "u:binh")).toMatchObject({ convId: null, unread: 0, typing: false });
    expect(item(state, "u:chi")).toMatchObject({ convId: 1, unread: 2, typing: true });
  });

  it("tin riêng với người không phải bạn không có nhà", () => {
    const state = world({ convs: [conv(1, "dm", ["an", "la"], { unread: 3 })] });
    expect(keys(state)).toEqual(["me"]);
  });

  it("mình đang ẩn thì nhà tối", () => {
    const state = world({ me: { status: "invisible" } });
    expect(item(state, "me")).toMatchObject({ label: "Đang ẩn", light: "off" });
  });

  it("ô cửa nhóm: người không rõ trạng thái màu xám, người có mặt lên trước", () => {
    const state = world({
      buddies: [friend("binh"), friend("chi", "Bạn bè", { status: "offline" })],
      people: [user("la1")],
      convs: [
        conv(2, "group", ["chi", "la1", "an", "binh"]),
        conv(3, "group", ["chi", "l1", "l2", "l3", "l4", "l5", "binh", "an"]),
        conv(4, "group", ["chi", "la1"]),
      ],
    });
    expect(item(state, "c:2").windows).toEqual(["on", "on", "unknown", "off"]);
    expect(item(state, "c:3").windows)
      .toEqual(["on", "on", "unknown", "unknown", "unknown", "unknown"]);
    expect(item(state, "c:4")).toMatchObject({ windows: ["unknown", "off"], light: "off" });
  });

  it("phòng: chưa tải số đếm thì đoán theo thành viên đã biết", () => {
    const state = world({
      people: [user("la"), user("vang", { status: "offline" })],
      convs: [
        conv(7, "room", ["an", "la"], { category: "Công nghệ" }),
        conv(8, "room", ["an", "vang", "x"]),
      ],
    });
    expect(item(state, "c:7")).toMatchObject({ place: "net", online: null, light: "on" });
    expect(item(state, "c:8")).toMatchObject({ online: null, light: "off" });
    const rooms = [{ id: 7, online_count: 0 }, { id: 8, online_count: 4 }];
    expect(item(state, "c:7", rooms)).toMatchObject({ online: 0, light: "off" });
    expect(item(state, "c:8", rooms)).toMatchObject({ online: 4, light: "on" });
  });
});

describe("bố cục và dây điện", () => {
  const items = streetItems(
    world({
      buddies: Array.from({ length: 30 }, (_, i) => friend(`u${i}`)),
      convs: [conv(1, "group", ["an"]), conv(2, "room", ["an"])],
    }),
    null,
  );

  it("nhà xếp không chồng nhau, cột điện phủ hết bề ngang", () => {
    const plan = layout(items, 0.5, { minWidth: 44 });
    plan.items.reduce((right, house) => {
      expect(house.x - house.width / 2).toBeGreaterThanOrEqual(right);
      expect(house.width).toBeGreaterThanOrEqual(44);
      return house.x + house.width / 2;
    }, 0);
    expect(plan.poles[0]).toBe(8);
    expect(plan.poles.at(-1)).toBeGreaterThanOrEqual(plan.width);
    expect(plan.items.at(-2).height).toBe(64); // khu tập thể 128 * 0.5
  });

  it("minWidth nhận hàm để mỗi ô rộng theo bảng tên riêng", () => {
    const wide = (entry) => (entry.key === "u:u0" ? 140 : 0);
    const plan = layout(items, 0.5, { minWidth: wide });
    const plain = layout(items, 0.5);
    plan.items.forEach((house, i) => {
      expect(house.width).toBe(house.key === "u:u0" ? 140 : plain.items[i].width);
    });
    // Tỉ lệ 0 (dải thu gọn): bề ngang chỉ còn do bảng tên quyết định.
    const plates = layout(items, 0, { minWidth: () => 60, gap: 6, padding: 0 });
    expect(plates.width).toBe(items.length * 66 - 6);
  });

  it("mảnh đất trống có cỡ riêng", () => {
    const [lot] = layout([{ key: "lot", kind: "lot" }], 0.5).items;
    expect(lot).toMatchObject({ width: LOT_SIZE.width / 2, height: LOT_SIZE.height / 2 });
  });

  it("danh sách rỗng vẫn có ít nhất hai cột", () => {
    const plan = layout([], 1);
    expect(plan.items).toEqual([]);
    expect(plan.width).toBe(48);
    expect(plan.poles.length).toBeGreaterThanOrEqual(2);
  });

  it("dây liền tại cột và không NaN ngoài biên", () => {
    const { poles } = layout(items, 1);
    for (const pole of poles) {
      expect(wireY(pole - 0.001, poles, 1)).toBeCloseTo(wireY(pole + 0.001, poles, 1), 2);
      expect(wireY(pole, poles, 1)).toBeCloseTo(21);
    }
    expect(wireY((poles[0] + poles[1]) / 2, poles, 1)).toBeCloseTo(34);
    expect(wireY(-500, poles, 1)).toBeCloseTo(21);
    expect(wireY(1e6, poles, 1)).toBeCloseTo(21);
  });
});

describe("tín hiệu", () => {
  const state = world({
    buddies: [friend("binh")],
    convs: [
      conv(1, "dm", ["an", "binh"]), conv(2, "dm", ["an", "la"]),
      conv(3, "group", ["an", "binh"]), conv(4, "room", ["an"]),
    ],
  });
  const route = (convId, sender) => signalRoute({ convId, sender }, state);

  it("đường đi của tin riêng, nhóm, phòng và người lạ", () => {
    expect(route(1, "binh")).toEqual({ from: "u:binh", to: "me" });
    expect(route(1, "an")).toEqual({ from: "me", to: "u:binh" });
    expect(route(2, "la")).toBeNull();
    expect(route(2, "an")).toBeNull();
    expect(route(3, "binh")).toEqual({ from: "c:3", to: "me" });
    expect(route(4, "an")).toEqual({ from: "me", to: "c:4" });
    expect(route(99, "binh")).toBeNull();
  });

  const message = (id, kind = "text") => ({
    id, kind, conv_id: 1, sender: "an", text: "chào",
  });

  // Hàm chỉ thấy tin nhắn, nên ack trước hay msg.new trước đều là cùng một id.
  it("ack và msg.new của cùng một tin chỉ phát một lần", () => {
    const gate = createSignalGate();
    expect(gate(message(10))).toEqual(
      { seq: 1, kind: "message", convId: 1, sender: "an", text: "chào" },
    );
    expect(gate(message(10))).toBeNull();
    expect(gate(message(12))).toMatchObject({ seq: 2 });
    expect(gate(message(11))).toMatchObject({ seq: 3 }); // đến lệch thứ tự vẫn phát
    expect(gate(message(12))).toBeNull();
  });

  it("tin BUZZ phát kiểu buzz, tin hệ thống không phát, bộ nhớ id có giới hạn", () => {
    const gate = createSignalGate(2);
    expect(gate(message(1, "buzz"))).toMatchObject({ kind: "buzz" });
    expect(gate(message(2, "system"))).toBeNull();
    gate(message(3));
    gate(message(4));
    expect(gate(message(4))).toBeNull();
    expect(gate(message(1))).not.toBeNull(); // id cũ nhất đã bị quên
  });
});

describe("nhãn đọc được", () => {
  const buddies = [friend("binh", "Bạn bè", { display_name: "Lê Văn Bình" })];

  it("nhà mình bắt đầu bằng chữ trên bảng và nói bấm để mở hồ sơ", () => {
    const me = (status) => houseLabel(item(world({ me: { status } }), "me"));
    expect(me("online")).toBe("Nhà mình, AN, trực tuyến, mở hồ sơ");
    expect(me("invisible")).toBe("Đang ẩn, AN, mở hồ sơ");
  });

  it("chữ trên bảng không nằm trong tên đầy đủ thì được đọc thêm", () => {
    const home = item(world({ buddies }), "u:binh");
    expect(houseLabel(home)).toBe("Lê Văn Bình, trực tuyến");
    expect(houseLabel({ ...home, label: "Văn  Bình", unread: 2 }))
      .toBe("Văn  Bình, Lê Văn Bình, trực tuyến, 2 tin chưa đọc");
  });
});

describe("cỡ dãy phố theo cửa sổ", () => {
  const height = (w, h) => wideHeight(wideScaleFor(w, h));

  it("giữ số đo đã chốt", () => {
    expect(height(1366, 650)).toBe(188);
    expect(height(1440, 900)).toBe(240);
    expect(height(375, 812)).toBe(166);
  });

  it("cửa sổ thấp không quá 31% chiều cao, tối thiểu 103px", () => {
    expect(height(1200, 400)).toBe(124);
    expect(height(1200, 300)).toBe(103);
    for (let h = 340; h < 900; h += 7) expect(height(1200, h)).toBeLessThanOrEqual(h * 0.31);
  });
});

describe("lên đèn", () => {
  it("xong dưới 1,2 giây với bất kỳ số nhà nào", () => {
    for (const count of [1, 2, 8, 30, 500]) {
      const last = Math.round((count - 1) * wakeStep(count));
      expect(WAKE_START + last + WAKE_FADE).toBeLessThan(1200);
    }
  });
});

describe("lời thoại", () => {
  const talk = (key, x, width = 160, text = "chào") => ({ key, x, width, text });
  const dots = (key, x) => talk(key, x, 44, null);
  const clash = (a, b) => a.row === b.row && a.left < b.left + b.width && b.left < a.left + a.width;
  const check = (placed, blocks = []) => {
    placed.forEach((a, i) => {
      placed.slice(i + 1).forEach((b) => expect(clash(a, b)).toBe(false));
      for (const block of blocks) {
        if (block.row !== undefined && block.row !== a.row) continue;
        expect(a.left + a.width <= block.left || a.left >= block.right).toBe(true);
      }
    });
  };

  it("tối đa 3, tin có chữ trước ba chấm", () => {
    const picked = pickTalks([dots("a", 0), dots("b", 0), talk("c", 0), talk("d", 0)]);
    expect(picked.map((t) => t.key)).toEqual(["c", "d", "a"]);
  });

  it("không đè nhau; hết chỗ thì bỏ cái ưu tiên thấp nhất", () => {
    const list = [talk("a", 100), talk("b", 120), dots("c", 110)];
    const placed = placeTalks(list, { rowWidth: 190 });
    check(placed);
    expect(placed.map((p) => p.key)).toEqual(["a", "b"]);
    for (let gap = 0; gap < 200; gap += 9) {
      check(placeTalks(
        [talk("a", 200), talk("b", 200 + gap), talk("c", 200 - gap / 2)], { rowWidth: 500 },
      ));
    }
  });

  it("tránh cụm nút và chỉ tránh nút mép ở hàng dưới", () => {
    const blocks = [{ left: 160, right: 375 }, { left: 0, right: 56, row: 0 }];
    const list = [talk("a", 150), talk("b", 40), dots("c", 300)];
    const placed = placeTalks(list, { rowWidth: 700, from: 0, view: 375, blocks });
    check(placed, blocks);
    expect(placed.length).toBeGreaterThanOrEqual(2);
  });

  it("nhà đang thấy thì lời thoại nằm trọn trong màn hình", () => {
    const [a] = placeTalks([talk("a", 690)], { rowWidth: 900, from: 400, view: 300 });
    expect(a.left + a.width).toBeLessThanOrEqual(700);
  });
});

// Dãy phố "Xóm lên đèn": mỗi người là một nhà, tin nhắn là đốm sáng chạy trên dây.
// Mọi vị trí được tính ra số từ layout() nên không phải đo DOM sau khi vẽ.
import {
  memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState,
} from "react";
import {
  houseLabel, layout, lightOf, pickTalks, placeTalks, poleXs, signalRoute, streetItems,
  WAKE_START, wakeStep, wireY,
} from "../street.js";
import { signalsAfter } from "../useChat.js";
import {
  Art, artWidth, drops, KERB, Stage, STRIP_HEIGHT, STRIP_SCALE, useTextMeasure, useWideScale,
  useWidth, wideHeight,
} from "./Scene.jsx";
import { Icon } from "./ui.jsx";

const STORE_KEY = "xomchat.street";
const SMALL_HEIGHT = 34;
const PLATE = { wide: { font: 13, pad: 7 }, strip: { font: 12, pad: 6 } };
const PLATE_MAX = 140;
const HINT_WIDTH = 190; // khung hẹp thì co lại, không dưới HINT_LEAST
const HINT_LEAST = 130;
const HINT = "Xóm còn vắng. Mời bạn về ở cạnh nhà.";
const MAX_PULSES = 6;
const MAX_TALKS = 3;
const TALK_TTL = 5000;
const TALK_MAX = 210;
// Bề ngang nút "tin chưa đọc" ở mép (kể cả lề), để bong bóng và tiêu điểm tránh ra.
const EDGE_ROOM = { wide: 136, narrow: 56, small: 44 };
const SVG_NS = "http://www.w3.org/2000/svg";

// Màn đăng nhập và splash lấy cảnh không tương tác từ đây.
export { Scene } from "./Scene.jsx";

// --- Hook nhỏ ---------------------------------------------------------------

const reducedQuery = () => window.matchMedia("(prefers-reduced-motion: reduce)");

function useReducedMotion() {
  const [reduced, setReduced] = useState(() => reducedQuery().matches);
  useEffect(() => {
    const query = reducedQuery();
    const update = () => setReduced(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return reduced;
}

/** Hàm có danh tính cố định nhưng luôn gọi bản mới nhất. */
function useStable(fn) {
  const ref = useRef(fn);
  ref.current = fn;
  return useCallback((...args) => ref.current?.(...args), []);
}

// --- Một ngôi nhà bấm được --------------------------------------------------

const countText = (n) => (n > 99 ? "99+" : String(n));

function sameItem(a, b) {
  return Object.keys(b).every((key) =>
    key === "windows" ? String(a[key]) === String(b[key]) : a[key] === b[key],
  );
}

function sameHouse(prev, next) {
  return Object.keys(next).every((key) =>
    key === "item" ? sameItem(prev.item, next.item) : prev[key] === next[key],
  );
}

const HouseButton = memo(function HouseButton({
  item, left, width, height, scale, kerb, small, active, tabbable, present, delay, hint, onPick,
}) {
  const art = artWidth(item) * scale;
  const column = width - hint; // `hint` là bề ngang chỗ dành cho lời nhắc, 0 nếu không có
  return (
    <button
      type="button" data-key={item.key}
      className={`street-house kind-${item.kind}${item.light === "off" && item.kind !== "lot" ? " is-off" : ""}`}
      style={{ left, width, height, "--delay": delay === null ? undefined : `${delay}ms` }}
      tabIndex={tabbable ? 0 : -1}
      aria-label={houseLabel(item, present)}
      aria-current={active ? "true" : undefined}
      onClick={() => onPick(item)}
    >
      <span className="street-column" style={{ width: column }}>
        {!small && <Art item={item} scale={scale} />}
        <span className="street-base" style={{ height: small ? SMALL_HEIGHT : kerb }}>
          <span className="street-plate">
            {small && item.kind !== "lot" && <i className={`street-bulb ${item.light}`} />}
            <span className="street-name">{item.label}</span>
            {small && item.unread > 0 && <b className="street-count">{countText(item.unread)}</b>}
          </span>
        </span>
      </span>
      {hint > 0 && (
        <span className="street-hint" style={{ bottom: kerb + 8, width: hint - 10 }}>{HINT}</span>
      )}
      {!small && item.unread > 0 && (
        <span
          className="street-mail"
          // Mép phải trùng mép tường: phong thư nằm trọn trong nhà của nó.
          style={{ right: Math.max(0, (column - art) / 2), bottom: kerb + 1 }}
        >
          <svg viewBox="0 0 12 9" aria-hidden="true"><path d="M.7.7h10.6v7.6H.7zM.7 1l5.3 4 5.3-4" /></svg>
          {countText(item.unread)}
        </span>
      )}
    </button>
  );
}, sameHouse);

// --- Đốm sáng, rung, lời thoại ----------------------------------------------

/**
 * Cho một đốm chạy dọc dây từ x1 tới x2. Trả về animation, hoặc null khi đã đủ
 * số đốm cho phép.
 */
function runPulse(layer, running, { x1, x2, poles, scale }) {
  if (!layer || running.size >= MAX_PULSES) return null;
  const dot = document.createElementNS(SVG_NS, "circle");
  dot.setAttribute("r", String(Math.max(3.5, 4.5 * Math.sqrt(scale))));
  dot.setAttribute("class", "street-pulse");
  layer.append(dot);
  const steps = 32;
  const frames = Array.from({ length: steps + 1 }, (_, i) => {
    const x = x1 + ((x2 - x1) * i) / steps;
    return { transform: `translate(${x}px, ${wireY(x, poles, scale)}px)` };
  });
  const duration = Math.min(1200, 350 + Math.abs(x2 - x1) * 0.7);
  const animation = dot.animate(frames, { duration, easing: "ease-in-out", fill: "both" });
  running.add(animation);
  const done = () => {
    running.delete(animation);
    dot.remove();
  };
  animation.onfinish = done;
  animation.oncancel = done;
  return animation;
}

const oneLine = (text) => {
  const chars = [...(text ?? "").replace(/\s+/g, " ").trim()];
  return chars.length > 80 ? `${chars.slice(0, 80).join("")}…` : chars.join("");
};

function Talk({ talk, bottom }) {
  const tail = Math.min(Math.max(8, talk.x - talk.left - 5), talk.width - 16);
  return (
    <div
      className={`street-talk${talk.text === null ? " is-typing" : ""}`}
      style={{ left: talk.left, width: talk.width, bottom: bottom + talk.row * 30, "--tail": `${tail}px` }}
    >
      {talk.text === null ? (
        <span className="street-dots" aria-hidden="true"><i /><i /><i /></span>
      ) : (
        <p>{talk.text}</p>
      )}
    </div>
  );
}

/** Gắn thuộc tính tạm lên một nhà; React không đụng tới nên memo vẫn nguyên. */
function mark(row, timers, key, name, ms) {
  const node = row?.querySelector(`[data-key="${CSS.escape(key)}"]`);
  if (!node) return;
  const id = `${name}/${key}`;
  clearTimeout(timers.get(id));
  node.removeAttribute(name);
  void node.offsetWidth; // cho hoạt cảnh chạy lại từ đầu
  node.setAttribute(name, "");
  timers.set(id, setTimeout(() => node.removeAttribute(name), ms));
}

// --- Nút tin chưa đọc ở mép -------------------------------------------------

/** Tự nghe cuộn để cuộn không làm vẽ lại cả dãy nhà. */
const Edges = memo(function Edges({ scroller, unread, view, width, rightInset, cover, onGo }) {
  const [hidden, setHidden] = useState({ left: 0, right: 0, leftX: null, rightX: null });
  useEffect(() => {
    const node = scroller.current;
    let frame = 0;
    const count = () => {
      frame = 0;
      // Nhà nằm dưới nút cũng là khuất; ở đầu và cuối dãy thì không có nút nào che.
      const start = node.scrollLeft;
      const end = start + node.clientWidth;
      const from = start + (start > 0 ? cover : 0);
      const to = end - rightInset - (end < node.scrollWidth - 1 ? cover : 0);
      const next = { left: 0, right: 0, leftX: null, rightX: null };
      for (const { x, n } of unread) {
        if (x < from) {
          next.left += n;
          next.leftX = x; // duyệt từ trái sang nên đây là nhà gần khung nhất
        } else if (x > to) {
          next.right += n;
          next.rightX ??= x;
        }
      }
      setHidden((old) =>
        Object.keys(next).every((key) => old[key] === next[key]) ? old : next,
      );
    };
    const later = () => {
      frame ||= requestAnimationFrame(count);
    };
    count();
    node.addEventListener("scroll", later, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      node.removeEventListener("scroll", later);
    };
  }, [scroller, unread, view, width, rightInset, cover]);

  return (
    <>
      {["left", "right"].map((side) => hidden[side] > 0 && (
        <button
          key={side} type="button" className={`street-edge at-${side}`}
          aria-label={`${countText(hidden[side])} tin chưa đọc`}
          onClick={() => onGo(hidden[`${side}X`])}
        >
          <Icon name="back" size={14} />
          <span>{countText(hidden[side])}<span className="words"> tin chưa đọc</span></span>
        </button>
      ))}
    </>
  );
});

const Chevron = ({ down }) => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={down ? "M6 9l6 6 6-6" : "M6 15l6-6 6 6"} />
  </svg>
);

const storedSmall = () => {
  try {
    return localStorage.getItem(STORE_KEY) === "small";
  } catch {
    return false;
  }
};

// --- Dãy phố ----------------------------------------------------------------

export default function Street({ state, rooms, signals, mode, onOpen, onMe, onHome, onAddFriend }) {
  const strip = mode === "strip";
  const [collapsed, setCollapsed] = useState(storedSmall);
  const small = strip && collapsed;
  const big = useWideScale();
  const scale = small ? 0 : strip ? STRIP_SCALE : big;
  const height = small ? SMALL_HEIGHT : strip ? STRIP_HEIGHT : wideHeight(big);
  const kerb = small ? 0 : strip ? KERB.strip : KERB.wide;
  const plate = strip ? PLATE.strip : PLATE.wide;

  const measure = useTextMeasure();
  const reduced = useReducedMotion();
  const scroller = useRef(null);
  const row = useRef(null);
  const tools = useRef(null);
  const pulses = useRef(null);
  const view = useWidth(scroller);
  const online = state.connection === "online";

  // Cụm nút góc phải: chừa đúng bề ngang của nó ở cuối dãy.
  const [toolsWidth, setToolsWidth] = useState(0);
  useLayoutEffect(() => {
    const node = tools.current;
    if (!node) {
      setToolsWidth(0);
      return undefined;
    }
    const update = () => setToolsWidth(node.offsetWidth);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(node);
    return () => observer.disconnect();
  }, [strip]);

  // --- Danh sách và bố cục ---
  const items = useMemo(() => {
    const list = streetItems(state, rooms);
    if (!list.length) return list;
    const at = list.reduce((end, item, i) => (item.kind === "friend" ? i + 1 : end), 1);
    const lot = { key: "lot", kind: "lot", label: "Mời bạn", light: "off", unread: 0, convId: null };
    return [...list.slice(0, at), lot, ...list.slice(at)];
  }, [state, rooms]);
  const hint = !strip && !items.some((item) => item.kind === "friend");

  const plateWidth = (item) => {
    let width = measure(item.label, plate.font) + plate.pad * 2 + 2;
    if (small) {
      if (item.kind !== "lot") width += 14;
      if (item.unread > 0) width += measure(countText(item.unread), 11, "text", 700) + 14;
    }
    return Math.min(PLATE_MAX, Math.ceil(width));
  };
  const cell = (item) => Math.max(scale ? artWidth(item) * scale + 2 : 0, plateWidth(item));
  const padding = small || (view && view < 440) ? 8 : 24;
  // Lời nhắc co theo chỗ còn lại cạnh nhà mình và mảnh đất, để không bị cắt ở điện thoại.
  let hintWidth = 0;
  if (hint) {
    const [me, lot] = items;
    const room = view ? view - cell(me) - cell(lot) - 3 - padding * 2 : HINT_WIDTH;
    hintWidth = Math.floor(Math.max(HINT_LEAST, Math.min(HINT_WIDTH, room)));
  }
  const plan = layout(items, scale, {
    gap: small ? 6 : 3,
    padding,
    minWidth: (item) => cell(item) + (item.kind === "lot" ? hintWidth : 0),
  });
  // Dải thu gọn đặt nút ngoài vùng cuộn; dải thấp thì nút nổi trên trời.
  const tail = strip && !small && toolsWidth ? Math.max(0, toolsWidth + 16 - padding) : 0;
  const width = Math.ceil(Math.max(plan.width + tail, view));
  const houses = plan.items.map((slot, i) => ({
    ...slot,
    item: items[i],
    art: slot.height,
    // Ô có lời nhắc: nhà (mảnh đất) nằm lệch trái, chỗ còn lại để chữ.
    x: items[i].kind === "lot" ? slot.x - hintWidth / 2 : slot.x,
    left: slot.x - slot.width / 2,
  }));
  const wires = small ? { lit: "", unlit: "" } : drops(houses, { width, height, kerb, scale, online });

  const scene = useRef(null);
  scene.current = { houses, width, scale, small };

  // --- Lên đèn lần lượt ---
  const [phase, setPhase] = useState("dark"); // dark -> waking -> lit
  const ready = online && Boolean(state.me);
  useEffect(() => {
    if (!ready) {
      setPhase("dark");
      return undefined;
    }
    const start = setTimeout(() => setPhase("waking"), WAKE_START);
    const end = setTimeout(() => setPhase("lit"), 1300);
    return () => {
      clearTimeout(start);
      clearTimeout(end);
    };
  }, [ready]);
  const delays = new Map();
  if (phase !== "lit" && houses.length) {
    const home = houses[0].x;
    const step = wakeStep(houses.length);
    [...houses]
      .sort((a, b) => Math.abs(a.x - home) - Math.abs(b.x - home))
      .forEach((house, rank) => delays.set(house.item.key, Math.round(rank * step)));
  }

  // --- Tín hiệu trên dây ---
  const running = useRef(new Set());
  const timers = useRef(new Map());
  const [talks, setTalks] = useState([]); // [{ key, convId, text }]
  const newest = signals.at(-1)?.seq ?? 0;
  const lastSeq = useRef(newest); // lúc mới mount thì bỏ qua tín hiệu cũ

  /** Một tin đi qua dây: lời thoại, đốm sáng, rung. */
  const showSignal = (signal) => {
    const route = signalRoute(signal, state);
    const now = scene.current;
    if (!route || now.small || document.hidden) return;

    const mine = signal.sender === state.me.username;
    if (signal.kind === "message" && !mine && signal.convId !== state.activeId) {
      const key = route.from;
      setTalks((list) => {
        if (!list.some((t) => t.key === key) && list.length >= MAX_TALKS) return list;
        const id = `talk/${key}`;
        clearTimeout(timers.current.get(id));
        timers.current.set(id, setTimeout(() => {
          setTalks((old) => old.filter((t) => t.key !== key));
        }, TALK_TTL));
        const talk = { key, convId: signal.convId, text: oneLine(signal.text) };
        return [...list.filter((t) => t.key !== key), talk];
      });
    }

    const buzz = signal.kind === "buzz";
    if (reduced) {
      mark(row.current, timers.current, buzz ? route.to : route.from, "data-flash", 1000);
      return;
    }
    const from = now.houses.find((h) => h.item.key === route.from);
    const to = now.houses.find((h) => h.item.key === route.to);
    if (!from || !to) return;
    const animation = runPulse(pulses.current, running.current, {
      x1: from.x, x2: to.x, poles: poleXs(now.width, now.scale), scale: now.scale,
    });
    if (!buzz) return;
    const shake = () => mark(row.current, timers.current, route.to, "data-shake", 950);
    if (animation) animation.finished.then(shake, () => {});
    else shake();
  };

  useEffect(() => {
    // Nhiều tin có thể tới trong cùng một lượt vẽ: xử lý hết, theo đúng thứ tự.
    const fresh = signalsAfter(signals, lastSeq.current);
    if (!fresh.length) return;
    lastSeq.current = newest;
    fresh.forEach(showSignal);
  }, [newest]); // eslint-disable-line react-hooks/exhaustive-deps

  // Mở cuộc chat thì tin đã đọc: bỏ hẳn lời thoại, về đầu xóm không hiện lại.
  useEffect(() => {
    setTalks((list) =>
      list.some((t) => t.convId === state.activeId)
        ? list.filter((t) => t.convId !== state.activeId)
        : list,
    );
  }, [state.activeId]);

  // Thu gọn thì không còn đốm và lời thoại.
  useEffect(() => {
    if (!small) return;
    running.current.forEach((animation) => animation.cancel());
    setTalks([]);
  }, [small]);

  useEffect(() => {
    const animations = running.current;
    const pending = timers.current;
    return () => {
      animations.forEach((animation) => animation.cancel());
      pending.forEach(clearTimeout);
    };
  }, []);

  // Giảm chuyển động: nhà vừa bắt đầu gõ được viền bảng tên một giây.
  const typingKeys = items
    .filter((item) => item.typing && item.convId !== state.activeId)
    .map((item) => item.key);
  const wasTyping = useRef([]);
  useEffect(() => {
    if (reduced) {
      for (const key of typingKeys) {
        if (!wasTyping.current.includes(key)) {
          mark(row.current, timers.current, key, "data-flash", 1000);
        }
      }
    }
    wasTyping.current = typingKeys;
  }, [typingKeys.join(), reduced]); // eslint-disable-line react-hooks/exhaustive-deps

  const candidates = [];
  if (!small && online) {
    const at = new Map(houses.map((h) => [h.item.key, h.x]));
    // Tin mới nhất được xếp chỗ trước.
    for (const talk of [...talks].reverse()) {
      if (talk.convId === state.activeId || !at.has(talk.key)) continue;
      const text = measure(talk.text, 13, "text", 400);
      candidates.push({ ...talk, x: at.get(talk.key), width: Math.min(TALK_MAX, Math.ceil(text) + 22) });
    }
    for (const key of typingKeys) {
      if (!at.has(key) || candidates.some((t) => t.key === key)) continue;
      candidates.push({ key, x: at.get(key), width: 44, text: null });
    }
  }
  const spoken = pickTalks(candidates, MAX_TALKS);

  // Đang có lời thoại thì cuộn tới đâu xếp lại tới đó, để không chui xuống dưới nút.
  const [, setScrolled] = useState(0);
  const talking = spoken.length > 0;
  useEffect(() => {
    if (!talking) return undefined;
    const node = scroller.current;
    let frame = 0;
    const later = () => {
      frame ||= requestAnimationFrame(() => {
        frame = 0;
        setScrolled(node.scrollLeft);
      });
    };
    node.addEventListener("scroll", later, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      node.removeEventListener("scroll", later);
    };
  }, [talking]);

  const edgeRoom = small ? EDGE_ROOM.small : view <= 760 ? EDGE_ROOM.narrow : EDGE_ROOM.wide;
  const talkSpots = () => {
    const from = scroller.current?.scrollLeft ?? 0;
    const blocks = [];
    if (strip) {
      // Cụm nút góc phải chiếm cả hai hàng; nút ở mép chỉ chạm hàng dưới.
      blocks.push({ left: from + view - toolsWidth - 14, right: from + view });
      if (houses.some((h) => h.item.unread > 0 && h.x < from)) {
        blocks.push({ left: from, right: from + edgeRoom, row: 0 });
      }
      if (houses.some((h) => h.item.unread > 0 && h.x > from + view - tail)) {
        blocks.push({ left: from + view - edgeRoom, right: from + view, row: 0 });
      }
    }
    return placeTalks(spoken, { rowWidth: width, from, view, blocks });
  };
  // Cảnh thấp thì hạ lời thoại xuống cho hàng trên không bị cắt.
  const talkBottom = strip ? 44 : Math.min(kerb + 62 * scale, height - 60);

  // --- Cuộn ---
  const behavior = reduced ? "auto" : "smooth";
  const goTo = useStable((x) => {
    const node = scroller.current;
    node.scrollTo({ left: x - node.clientWidth / 2, behavior });
  });

  useEffect(() => {
    const node = scroller.current;
    const wheel = (event) => {
      if (event.ctrlKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return;
      const end = node.scrollWidth - node.clientWidth;
      const delta = event.deltaY * (event.deltaMode === 1 ? 16 : 1);
      // Không còn gì để cuộn theo hướng này thì trả bánh xe cho trang.
      if (end <= 0 || (delta < 0 && node.scrollLeft <= 0)) return;
      if (delta > 0 && node.scrollLeft >= end - 1) return;
      event.preventDefault();
      node.scrollLeft += delta;
    };
    node.addEventListener("wheel", wheel, { passive: false });
    return () => node.removeEventListener("wheel", wheel);
  }, []);

  // --- Bàn phím: một điểm dừng Tab, mũi tên đi giữa các nhà ---
  const active = strip ? items.find((i) => i.convId !== null && i.convId === state.activeId) : null;
  const [cursor, setCursor] = useState(null);
  const current = items.some((i) => i.key === cursor) ? cursor : (active?.key ?? items[0]?.key);

  const reveal = (key) => {
    const house = houses.find((h) => h.item.key === key);
    const node = scroller.current;
    if (!house) return;
    const half = (house.item.kind === "lot" ? house.width - hintWidth : house.width) / 2;
    const edge = small ? edgeRoom : 8;
    const clear = strip && !small ? tail + 24 : edge;
    if (house.x - half < node.scrollLeft + edge) {
      node.scrollTo({ left: house.x - half - Math.max(24, edge), behavior });
    } else if (house.x + half > node.scrollLeft + node.clientWidth - clear) {
      node.scrollTo({ left: house.x + half + clear - node.clientWidth, behavior });
    }
  };

  const onKeyDown = (event) => {
    const at = items.findIndex((i) => i.key === current);
    const next = {
      ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: items.length - 1,
    }[event.key];
    if (next === undefined || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    const item = items[Math.min(items.length - 1, Math.max(0, next))];
    if (!item) return;
    setCursor(item.key);
    row.current
      .querySelector(`[data-key="${CSS.escape(item.key)}"]`)
      ?.focus({ preventScroll: true });
    reveal(item.key);
  };

  const onFocus = (event) => {
    const key = event.target.dataset.key;
    if (!key) return;
    setCursor(key);
    if (event.target.matches(":focus-visible")) reveal(key);
  };

  // Về đầu xóm bằng bàn phím: nút vừa bấm biến mất, trả tiêu điểm cho nhà vừa mở.
  const byKeyboard = useRef(false);
  useEffect(() => {
    const key = () => {
      byKeyboard.current = true;
    };
    const pointer = () => {
      byKeyboard.current = false;
    };
    document.addEventListener("keydown", key, true);
    document.addEventListener("pointerdown", pointer, true);
    return () => {
      document.removeEventListener("keydown", key, true);
      document.removeEventListener("pointerdown", pointer, true);
    };
  }, []);
  const opened = useRef(null);
  const wasStrip = useRef(strip);
  useEffect(() => {
    const back = wasStrip.current && !strip;
    wasStrip.current = strip;
    if (strip) {
      if (active) opened.current = active.key;
      return;
    }
    // Ô tìm ("Mời bạn") hay hộp thoại đã giữ tiêu điểm thì để yên.
    if (!back || !byKeyboard.current || document.activeElement !== document.body) return;
    if (document.querySelector("dialog[open]")) return;
    const key = items.some((i) => i.key === opened.current) ? opened.current : current;
    setCursor(key);
    row.current
      ?.querySelector(`[data-key="${CSS.escape(key)}"]`)
      ?.focus({ preventScroll: true });
  }, [strip, active?.key]); // eslint-disable-line react-hooks/exhaustive-deps

  const pick = useStable((item) => {
    setCursor(item.key);
    if (item.kind === "me") onMe?.();
    else if (item.kind === "lot") onAddFriend?.();
    else onOpen?.(item);
  });

  // Số người có mặt trong nhóm; ô cửa chỉ vẽ sáu người nên đếm từ thành viên.
  const friends = new Set(state.buddies.map((b) => b.username));
  const presentIn = (item) =>
    item.kind !== "group" ? 0 : (state.convs[item.convId]?.members ?? []).filter((name) => {
      if (name === state.me.username) return lightOf(state.me.status) !== "off";
      return friends.has(name) && lightOf(state.people[name]?.status) !== "off";
    }).length;

  const toggle = () => {
    setCollapsed(!collapsed);
    try {
      localStorage.setItem(STORE_KEY, collapsed ? "open" : "small");
    } catch {
      // Trình duyệt chặn lưu thì chỉ nhớ trong phiên này.
    }
  };

  const unread = useMemo(
    () => houses.filter((h) => h.item.unread > 0).map((h) => ({ x: h.x, n: h.item.unread })),
    [houses.map((h) => (h.item.unread > 0 ? `${h.x}:${h.item.unread}` : "")).join()], // eslint-disable-line react-hooks/exhaustive-deps
  );

  const dark = !online || phase === "dark";

  return (
    <nav
      className={`street ${small ? "is-small" : strip ? "is-strip" : "is-wide"}${online ? "" : " is-offline"}`}
      style={{ height }} aria-label="Xóm"
    >
      {/* Luôn có trong DOM để trình đọc màn hình nghe được khi nội dung đổi. */}
      <p className="street-outage" role="status">
        {!online && (small ? "Mất điện cả xóm. Đang nối lại…" : (
          <>
            <span>Mất điện cả xóm</span>
            <small>Không nối được máy chủ. Đang thử lại…</small>
          </>
        ))}
      </p>
      <div className="street-view">
        <div className="street-scroll" ref={scroller}>
          <div
            ref={row} onKeyDown={onKeyDown} onFocus={onFocus}
            className={`street-row${dark ? " blackout" : ""}${phase === "waking" && online ? " is-waking" : ""}`}
            style={{ width, height }}
          >
            {(() => {
              const buttons = houses.map(({ item, left, width: w, art }) => (
                <HouseButton
                  key={item.key} item={item} left={left} width={w}
                  height={small ? SMALL_HEIGHT : kerb + art} scale={scale} kerb={kerb} small={small}
                  active={Boolean(active) && item.key === active.key}
                  tabbable={item.key === current} present={presentIn(item)}
                  delay={phase === "waking" ? (delays.get(item.key) ?? 0) : null}
                  hint={item.kind === "lot" ? hintWidth : 0} onPick={pick}
                />
              ));
              if (small) return buttons;
              return (
                <Stage
                  width={width} height={height} kerb={kerb} scale={scale} {...wires}
                  pulseRef={pulses}
                  overlay={talking && talkSpots().map((talk) => (
                    <Talk key={talk.key} talk={talk} bottom={talkBottom} />
                  ))}
                >
                  {buttons}
                </Stage>
              );
            })()}
          </div>
        </div>
        <Edges
          scroller={scroller} unread={unread} view={view} width={width}
          rightInset={strip && !small ? tail : 0} cover={small ? edgeRoom : 0} onGo={goTo}
        />
      </div>
      {strip && (
        <div className="street-tools" ref={tools}>
          <button type="button" className="street-home" onClick={onHome}>Về đầu xóm</button>
          <button
            type="button" className="street-toggle" onClick={toggle}
            aria-label={collapsed ? "Mở dãy phố" : "Thu gọn"}
          >
            <Chevron down={collapsed} />
            <span>{collapsed ? "Mở dãy phố" : "Thu gọn"}</span>
          </button>
        </div>
      )}
    </nav>
  );
}

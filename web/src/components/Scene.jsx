// Phần cảnh thuần của xóm: trời, nhà xa, cột điện, vỉa hè, dây, cùng các hàm đo
// và hook kích thước. Phần bấm được và chuyển động nằm ở Street.jsx.
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  BLOCK_SIZE, houseShape, houseSize, layout, LOT_SIZE, PLACE_SIZE, poleXs, wideHeight,
  wideScaleFor, wireY,
} from "../street.js";
import { Building } from "./House.jsx";

export const STRIP_SCALE = 0.5;
export const STRIP_HEIGHT = 103;
export const KERB = { wide: 30, strip: 25 }; // vỉa hè, cũng là chỗ đặt bảng tên

// --- Hook và hàm đo ----------------------------------------------------------

const wideScale = () => wideScaleFor(window.innerWidth, window.innerHeight);
export { wideHeight };

export function useWideScale() {
  const [scale, setScale] = useState(wideScale);
  useEffect(() => {
    const update = () => setScale(wideScale());
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  return scale;
}

/** Bề ngang của khung chứa dãy phố, cập nhật khi khung đổi cỡ. */
export function useWidth(ref) {
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const node = ref.current;
    setWidth(node.clientWidth);
    const observer = new ResizeObserver(() => setWidth(node.clientWidth));
    observer.observe(node);
    return () => observer.disconnect();
  }, [ref]);
  return width;
}

/** Bề ngang chữ đo bằng canvas; đo lại mỗi khi phông tải xong. */
export function useTextMeasure() {
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let alive = true;
    const again = () => alive && setVersion((v) => v + 1);
    document.fonts.ready.then(again);
    document.fonts.addEventListener("loadingdone", again);
    return () => {
      alive = false;
      document.fonts.removeEventListener("loadingdone", again);
    };
  }, []);
  return useMemo(() => {
    const context = document.createElement("canvas").getContext("2d");
    const styles = getComputedStyle(document.documentElement);
    const families = {
      sign: styles.getPropertyValue("--font-sign") || "sans-serif",
      text: styles.getPropertyValue("--font-text") || "sans-serif",
    };
    const cache = new Map();
    return (text, px, family = "sign", weight = 600) => {
      const id = `${family}${weight}/${px}/${text}`;
      let width = cache.get(id);
      if (width === undefined) {
        context.font = `${weight} ${px}px ${families[family]}`;
        width = context.measureText(text).width;
        cache.set(id, width);
      }
      return width;
    };
    // `version` đổi thì bỏ bộ nhớ cũ: số đo trước đó dùng phông thay thế.
  }, [version]);
}

// --- Các mảnh của cảnh ------------------------------------------------------

/** Bề ngang hình vẽ (chưa nhân tỉ lệ), để đặt phong thư và tính ô nhà. */
export function artWidth(item) {
  if (item.kind === "lot") return LOT_SIZE.width;
  if (item.kind === "group") return BLOCK_SIZE.width;
  if (item.kind === "room") return PLACE_SIZE[item.place].width;
  return houseSize(houseShape(item.username)).width;
}

/** Bóng những nhà xa ở chân trời, cố định giữa các lần vẽ. */
function skyline(width, base, scale) {
  let seed = 21;
  const next = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  let x = 0;
  let d = `M0 ${base}`;
  let lamps = "";
  while (x < width) {
    const w = (26 + next() * 40) * scale;
    const top = base - (34 + next() * 62) * scale;
    d += `V${top.toFixed(1)}H${(x + w).toFixed(1)}`;
    if (next() > 0.6) lamps += `M${(x + w * 0.3).toFixed(1)} ${(top + 9 * scale).toFixed(1)}h${3 * scale}v${4 * scale}h${-3 * scale}z`;
    x += w;
  }
  return { houses: `${d}V${base}z`, lamps };
}

/** Lớp sau cùng: nhà xa, cột điện, vỉa hè. */
const Backdrop = memo(function Backdrop({ width, height, kerb, scale }) {
  const base = height - kerb;
  const far = skyline(width, base, scale);
  return (
    <>
      <svg className="street-layer street-back" width={width} height={height} aria-hidden="true">
        <path className="street-far" d={far.houses} />
        <path className="street-far-lamp" d={far.lamps} />
        {poleXs(width, scale).map((x) => (
          <g key={x} className="street-pole">
            <rect x={x - 8 * scale} y="2" width={8 * scale + 1} height={base - 2} />
            <rect x={x - 20 * scale} y={6 + 10 * scale} width={32 * scale + 1} height={Math.max(2, 4 * scale)} />
          </g>
        ))}
      </svg>
      <div className="street-kerb" style={{ height: kerb }} />
    </>
  );
});

/** Ba sợi dây chạy suốt và dây rẽ xuống từng mái; nhà sáng thì dây rẽ sáng. */
const Wires = memo(function Wires({ width, height, scale, lit, unlit, pulseRef }) {
  const main = useMemo(() => {
    const poles = poleXs(width, scale);
    return [0, 5, 11].map((offset) => {
      let d = "";
      for (let x = 0; x < width + 12; x += 12) {
        const at = Math.min(x, width);
        d += `${x ? "L" : "M"}${at} ${(wireY(at, poles, scale) + offset * scale).toFixed(1)}`;
      }
      return d;
    }).join("");
  }, [width, scale]);
  return (
    <svg className="street-layer street-wires" width={width} height={height} aria-hidden="true">
      <path className="street-wire" d={main} />
      <path className="street-drop" d={unlit} />
      <path className="street-drop is-lit" d={lit} />
      <g ref={pulseRef} />
    </svg>
  );
});

/** Đường dây rẽ của các nhà, tách làm hai nhóm sáng và tối. */
export function drops(houses, { width, height, kerb, scale, online }) {
  const poles = poleXs(width, scale);
  let lit = "";
  let unlit = "";
  for (const { item, x, art } of houses) {
    if (item.kind === "lot") continue;
    const from = wireY(x, poles, scale);
    const to = height - kerb - art + 14 * scale;
    const d = `M${x} ${from.toFixed(1)}Q${x + 7 * scale} ${((from + to) / 2).toFixed(1)} ${x + 4 * scale} ${to.toFixed(1)}`;
    if (online && item.light !== "off") lit += d;
    else unlit += d;
  }
  return { lit, unlit };
}

/** Mảnh đất trống: cỏ, cọc rào và tấm biển gỗ. */
function Lot({ scale }) {
  const { width, height } = LOT_SIZE;
  return (
    <svg
      className="street-lot-art" width={width * scale} height={height * scale}
      viewBox={`0 0 ${width} ${height}`} aria-hidden="true" focusable="false"
    >
      <path fill="#3d6b4a" d="M1 60q4-9 17-8 12-7 25-2 14-5 24 1 14-1 16 9z" />
      <path
        fill="none" stroke="#6fa56a" strokeWidth="2" strokeLinecap="round"
        d="M9 54l-3-8m3 8l1-10m0 10l4-7M66 53l-3-9m3 9l2-11m-1 11l5-7M50 55l-1-6m1 6l3-6"
      />
      <path stroke="#8a6248" strokeWidth="4" d="M4 60V36M80 60V36M28 58V30M56 58V30" />
      <path stroke="#8a6248" strokeWidth="2.5" d="M4 42l12 2M80 42l-12 2" />
      <rect x="13" y="8" width="58" height="30" rx="3" fill="#b98a5e" stroke="#6d4a35" strokeWidth="2.5" />
      <path stroke="#6d4a35" strokeWidth="3" strokeLinecap="round" d="M42 16v14M35 23h14" />
    </svg>
  );
}

export const Art = ({ item, scale }) =>
  item.kind === "lot" ? <Lot scale={scale} /> : <Building item={item} scale={scale} />;

/** Khung chung của cảnh: nền, nhà (children), dây, rồi những thứ nổi phía trên. */
export function Stage({ width, height, kerb, scale, lit, unlit, pulseRef, overlay, children }) {
  return (
    <>
      <Backdrop width={width} height={height} kerb={kerb} scale={scale} />
      {children}
      <Wires
        width={width} height={height} scale={scale} lit={lit} unlit={unlit}
        pulseRef={pulseRef}
      />
      {overlay}
    </>
  );
}

/**
 * Cảnh xóm không tương tác (dùng cho màn hình đăng nhập).
 * `items` cùng dạng với streetItems(); không vẽ bảng tên.
 */
export function Scene({ items, scale, height, blackout = false, ariaHidden = true, children }) {
  const fallback = useWideScale();
  const S = scale ?? fallback;
  const H = height ?? wideHeight(S);
  const kerb = S <= STRIP_SCALE ? KERB.strip : KERB.wide;
  const ref = useRef(null);
  const view = useWidth(ref);
  const plan = layout(items, S, { minWidth: (item) => artWidth(item) * S + 2 });
  const width = Math.max(plan.width, view);
  const houses = plan.items.map((slot, i) => ({ ...slot, item: items[i], art: slot.height }));
  const wires = drops(houses, { width, height: H, kerb, scale: S, online: !blackout });
  return (
    <div
      className={`street scene${blackout ? " blackout" : ""}`} style={{ height: H }}
      aria-hidden={ariaHidden || undefined}
    >
      <div className="street-scroll" ref={ref}>
        <div className="street-row" style={{ width, height: H }}>
          <Stage width={width} height={H} kerb={kerb} scale={S} {...wires}>
            {houses.map(({ item, x, width: w }) => (
              <div
                key={item.key} className="street-house"
                style={{ left: x - w / 2, width: w, paddingBottom: kerb }}
              >
                <Art item={item} scale={S} />
              </div>
            ))}
          </Stage>
        </div>
      </div>
      {children}
    </div>
  );
}

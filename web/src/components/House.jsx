// Mọi hình nhà của xóm, dùng cho cả dãy phố (cỡ lớn) lẫn biểu tượng 34×38.
// Hình chỉ vẽ một lần; đèn bật tắt hoàn toàn bằng CSS theo data-light (xem base.css).
import { memo } from "react";
import { STATUS_LABEL } from "../format.js";
import {
  BLOCK_SIZE, FLOOR, GROUND, houseShape, houseSize, lightOf, PLACE_SIZE, placeKind, ROOF,
} from "../street.js";

const DEFAULT_COLOR = "#5b86b8";
const BLOCK_COLOR = "#d9b26a";
const PLACE_COLOR = {
  tree: "#6c8f7b", cafe: "#a86a4b", net: "#5b86b8",
  stage: "#9a6a86", school: "#cfae62", kiosk: "#7f9a8c",
};
const SHUTTER = "#1f7a68";
const DOOR = "#1c5f58";
const ROOF_TILE = "#a8462f";
const WOOD = "#7b5a48";
const INOX = "#b9c8cf";
const LEAF = "#2f6d4a";
const CHAIR = "#b5432f";

// --- Nét vẽ chung -----------------------------------------------------------

/** Màu cố định; khi tắt đèn CSS trộn thêm màu đêm vào. */
const paint = (color) => ({ className: "h-paint", style: { "--f": color } });
const wall = { className: "h-wall" };
const glass = { className: "h-glass" };

function box(x, y, width, height, props, extra) {
  return <rect x={x} y={y} width={width} height={height} {...props} {...extra} />;
}

const line = (d, strokeWidth = 1) => <path className="h-line" strokeWidth={strokeWidth} d={d} />;

/** Nan chớp che ngang ô sáng, chỉ hiện khi đang bận. */
function slats(x, y, width, height) {
  const rows = [];
  for (let d = 5; d < height; d += 6) rows.push(`M${x} ${y + d}h${width}`);
  return <path className="h-slat" d={rows.join("")} />;
}

/** Đèn hiên. Ở cỡ biểu tượng, đèn đang sáng được phóng to và có quầng mới thấy. */
function lamp(x, y, mini, r = 3.6) {
  return (
    <>
      <circle className="h-lamp" cx={x} cy={y} r={r} />
      {mini && (
        <g className="h-glow">
          <circle className="h-halo" cx={x} cy={y} r={r * 3.4} />
          <circle className="h-lamp" cx={x} cy={y} r={r * 2.1} />
        </g>
      )}
    </>
  );
}

function frame({ width, height, viewBox, color, light, scale = 1, mini }, children) {
  return (
    <svg
      className="hart" data-light={light ?? "off"} aria-hidden="true" focusable="false"
      width={mini ? 34 : width * scale} height={mini ? 38 : height * scale}
      viewBox={viewBox ?? `0 0 ${width} ${height}`}
      preserveAspectRatio="xMidYMax meet" style={{ "--c": color }}
    >
      {children}
    </svg>
  );
}

// --- Nhà ống ----------------------------------------------------------------

function shutterWindow(x, y, width) {
  return (
    <>
      {box(x - 5, y - 1, 5, 21, paint(SHUTTER))}
      {box(x + width, y - 1, 5, 21, paint(SHUTTER))}
      {box(x, y, width, 19, glass)}
      {slats(x, y, width, 19)}
      {line(`M${x + width / 2} ${y}v19`)}
    </>
  );
}

function houseArt(shape, mini) {
  const { width: w, floors, roof, windows, balconies } = shape;
  const h = houseSize(shape).height;
  const door = h - GROUND;
  const tankX = w * 0.16;
  return (
    <>
      {roof === "gable" && <path {...paint(ROOF_TILE)} d={`M0 ${ROOF}L${w / 2} 5L${w} ${ROOF}z`} />}
      {roof === "tank" && (
        <>
          {box(tankX, 5, 22, 13, paint(INOX), { rx: 3 })}
          {line(
            `M${tankX + 7} 5v13m8-13v13M${tankX + 3} 18v6m16-6v6m-17-3h18` +
              `M${w - 14} ${ROOF}V6m-6 3h12m-10 4h8`,
            1.6,
          )}
        </>
      )}
      {roof === "attic" && (
        <>
          {box(w * 0.4, 8, w * 0.5, 16, wall)}
          {box(w * 0.4 - 3, 6, w * 0.5 + 6, 4, paint(ROOF_TILE))}
        </>
      )}
      {box(0, ROOF, w, h - ROOF, wall)}
      {box(w - 7, ROOF, 7, h - ROOF, { className: "h-shade" })}
      {box(0, ROOF - 2, w, 4, { className: "h-shade" })}
      {Array.from({ length: floors }, (_, i) => {
        const y = ROOF + i * FLOOR + 9;
        const posts = Array.from({ length: 8 }, (_, k) => `M${6 + (k * (w - 14)) / 7} ${y + 14}v8`);
        return (
          <g key={i}>
            {windows > 1 ? (
              <>
                {shutterWindow(13, y, 13)}
                {shutterWindow(w - 29, y, 13)}
              </>
            ) : (
              shutterWindow(w / 2 - 10, y, 17)
            )}
            {balconies[i] && (
              <>
                {line(`M4 ${y + 14}h${w - 10}M4 ${y + 22}h${w - 10}${posts.join("")}`, 1.5)}
                <path {...paint(LEAF)} d={`M8 ${y + 14}q-5-9 1-10 2-5 5 0 6 1 1 10z`} />
              </>
            )}
          </g>
        );
      })}
      {box(4, door + 3, w - 12, 5, paint(ROOF_TILE))}
      {box(w / 2 - 15, door + 13, 26, GROUND - 13, paint(DOOR))}
      {box(w / 2 - 12, door + 15, 20, 7, glass)}
      {line(`M${w / 2 - 2} ${door + 23}V${h}`)}
      {lamp(w - 13, door + 17, mini)}
    </>
  );
}

// --- Khu tập thể ------------------------------------------------------------

function blockArt(windows) {
  const { width: w, height: h } = BLOCK_SIZE;
  return (
    <>
      {box(12, 0, 22, 8, paint(INOX), { rx: 3 })}
      {line("M16 7v4m14-4v4", 2)}
      {box(2, 14, w - 4, h - 14, wall)}
      {box(0, 11, w, 5, { className: "h-shade" })}
      {Array.from({ length: 6 }, (_, i) => {
        const x = 11 + (i % 3) * 39;
        const y = 26 + Math.floor(i / 3) * 34;
        // Nhóm ít người: ô thừa bị đóng ván, không phải một thành viên "không rõ".
        if (windows && i >= windows.length) {
          return (
            <g key={i}>
              {box(x, y, 28, 20, { className: "h-shade" }, { "data-w": "empty" })}
              {line(`M${x} ${y}h28v20h-28zM${x} ${y + 7}h28M${x} ${y + 13}h28`)}
            </g>
          );
        }
        return (
          <g key={i}>
            {box(x, y, 28, 20, { className: "h-cell" }, { "data-w": windows?.[i] ?? "unknown" })}
            {/* "Chuồng cọp": lồng sắt đua ra ngoài ô cửa. */}
            {line(`M${x - 2} ${y - 2}h32v24h-32zM${x - 2} ${y + 11}h32M${x + 7} ${y - 2}v24m7-24v24m7-24v24`)}
          </g>
        );
      })}
      {box(50, 98, 26, h - 98, paint(DOOR))}
      {box(10, 100, 30, 14, glass)}
      {box(86, 100, 30, 14, glass)}
      {slats(10, 100, 30, 14)}
      {slats(86, 100, 30, 14)}
      {lamp(81, 98, false, 3)}
    </>
  );
}

// --- Địa điểm (phòng) -------------------------------------------------------

/** Mái hiên sọc hai màu của quán cà phê và quán net. */
function awning(width, color) {
  return Array.from({ length: 9 }, (_, i) => (
    <g key={i}>{box((i * width) / 9, 28, width / 9 + 0.5, 15, paint(i % 2 ? "#e8edf0" : color))}</g>
  ));
}

function shopFront(width, height, color) {
  return (
    <>
      {box(0, 8, width, height - 8, wall)}
      {box(10, 12, width - 20, 13, glass)}
      {box(10, 47, width - 20, 36, glass)}
      {slats(10, 47, width - 20, 36)}
      {awning(width, color)}
    </>
  );
}

const PLACE_ART = {
  tree: (mini) => (
    <g transform="translate(0 -4)">
      <path {...paint("#6a5046")} d="M56 142q6-40-4-62h22q-8 26 2 62z" />
      <path {...paint("#295c48")} d="M8 66q-10-30 22-34 10-30 40-24 30-4 34 24 26 10 14 36-14 20-40 12-20 14-38 2-26 4-32-16z" />
      {/* Rễ phụ, một chùm đã chạm đất; hai dây treo đèn lồng. */}
      {line("M20 74v22m22-16v62m44-62v36m22-42v26", 2)}
      {line("M30 74v12M96 70v12", 1.5)}
      {box(6, 126, 36, 5, paint("#a5785c"))}
      {box(10, 131, 4, 11, paint("#a5785c"))}
      {box(34, 131, 4, 11, paint("#a5785c"))}
      <circle {...glass} cx="30" cy="92" r="8" />
      {slats(22, 84, 16, 16)}
      {lamp(96, 89, mini, 7)}
    </g>
  ),
  cafe: (mini, w, h) => (
    <>
      {shopFront(w, h, CHAIR)}
      {[16, 48, 80].map((x) => (
        <path key={x} {...paint("#d93a2b")} d={`M${x} 96V72h4v10h16v14h-4v-9h-12v9z`} />
      ))}
      {lamp(110, 56, mini)}
    </>
  ),
  net: (mini, w, h) => (
    <>
      {shopFront(w, h, "#2c5fa8")}
      {[18, 50, 82].map((x) => (
        <g key={x}>
          {box(x - 1, 55, 20, 15, paint("#17305f"), { rx: 1 })}
          {box(x + 7, 70, 4, 6, paint("#17305f"))}
          {box(x + 3, 75, 12, 3, paint("#17305f"))}
        </g>
      ))}
      {box(10, 78, w - 20, 5, paint(WOOD))}
      {lamp(110, 56, mini)}
    </>
  ),
  stage: (mini, w) => (
    <>
      {box(4, 6, w - 8, 76, wall)}
      {box(14, 22, w - 28, 58, glass)}
      {slats(14, 22, w - 28, 58)}
      {/* Rèm đỏ sẫm: diềm trên và hai tấm buộc hai bên. */}
      <path {...paint("#8a2231")} d="M14 22h90v7q-11 9-22 0-12 9-23 0-11 9-23 0-11 9-22 0z" />
      <path {...paint("#8a2231")} d="M14 22h25q-2 27-17 34 9 8 11 24H14zM104 22H79q2 27 17 34-9 8-11 24h19z" />
      {line("M59 80V52M50 80h18", 3.5)}
      <circle {...paint("#14233f")} cx="59" cy="48" r="6.5" />
      {box(0, 80, w, 16, paint(WOOD))}
      {box(0, 80, w, 4, paint("#a5785c"))}
      {line("M6 11q13 7 26 0 14 7 27 0 13 7 27 0 13 7 26 0", 1.2)}
      {[19, 46, 72, 99].map((x) => (
        <circle key={x} {...glass} cx={x} cy="15" r="3.8" />
      ))}
      {lamp(9, 64, mini)}
    </>
  ),
  school: (mini) => (
    <>
      <path {...paint(ROOF_TILE)} d="M0 42L14 18h74l14 24z" />
      {line("M9 27h84M4 34h94", 1.2)}
      {box(4, 42, 94, 54, wall)}
      {[11, 69].map((x) => (
        <g key={x}>
          {box(x, 52, 22, 24, glass)}
          {slats(x, 52, 22, 24)}
          {line(`M${x} 64h22M${x + 11} 52v24`, 1.6)}
        </g>
      ))}
      {box(40, 56, 22, 36, paint(DOOR))}
      {line("M51 56v36")}
      {box(34, 92, 34, 4, paint(INOX))}
      {lamp(51, 49, mini)}
      {box(108, 4, 3, 92, paint(INOX))}
      <path {...paint("#d93a2b")} d="M108 5H86l5 8-5 8h22z" />
    </>
  ),
  kiosk: (mini, w) => (
    <>
      {box(14, 26, w - 28, 70, wall)}
      {box(24, 40, 70, 22, glass)}
      {slats(24, 40, 70, 22)}
      {box(16, 30, 4, 66, paint(WOOD))}
      {box(98, 30, 4, 66, paint(WOOD))}
      <path {...paint("#e07b39")} d="M2 38L20 14h86l10 12v5z" />
      {line("M26 34L41 14M52 32l11-18M78 29l7-15", 1.6)}
      {/* Hũ kẹo trên quầy. */}
      {[30, 46, 62].map((x, i) => (
        <g key={x}>
          {box(x, 51, 11, 12, paint(["#b5432f", "#2c5fa8", "#2f6d4a"][i]), { rx: 3 })}
          {box(x + 2, 48, 7, 4, paint(INOX))}
        </g>
      ))}
      {box(8, 62, w - 16, 6, paint("#a5785c"))}
      {box(12, 68, w - 24, 28, paint(WOOD))}
      {line("M36 68v28M59 68v28M82 68v28", 1.4)}
      {line("M88 30v11", 1.5)}
      {lamp(88, 45, mini)}
    </>
  ),
};

// --- Component --------------------------------------------------------------

export const House = memo(function House({ username, color, light, scale = 1 }) {
  const shape = houseShape(username);
  return frame(
    { ...houseSize(shape), color: color || DEFAULT_COLOR, light, scale },
    houseArt(shape, false),
  );
});

export const Block = memo(function Block({ windows, light, scale = 1 }) {
  return frame({ ...BLOCK_SIZE, color: BLOCK_COLOR, light, scale }, blockArt(windows));
});

function placeFrame({ kind, light, scale }, mini) {
  const known = Object.hasOwn(PLACE_ART, kind) ? kind : "kiosk";
  const { width, height } = PLACE_SIZE[known];
  return frame(
    { width, height, color: PLACE_COLOR[known], light, scale, mini },
    PLACE_ART[known](mini, width, height),
  );
}

export const Place = memo(function Place({ kind, light, scale = 1 }) {
  return placeFrame({ kind, light, scale }, false);
});

/** Một mục của streetItems -> đúng loại hình. */
export const Building = memo(function Building({ item, scale = 1 }) {
  if (item.kind === "group") {
    return <Block windows={item.windows} light={item.light} scale={scale} />;
  }
  if (item.kind === "room") {
    return <Place kind={item.place} light={item.light} scale={scale} />;
  }
  return (
    <House username={item.username} color={item.color} light={item.light} scale={scale} />
  );
});

/** Chỉ lấy tầng trệt và tầng ngay trên để cửa sổ còn đủ to. */
export const MiniHouse = memo(function MiniHouse({ username, color, light }) {
  const shape = houseShape(username);
  const { width, height } = houseSize(shape);
  return frame(
    {
      width, height, color: color || DEFAULT_COLOR, light, mini: true,
      viewBox: `0 ${height - GROUND - FLOOR} ${width} ${GROUND + FLOOR}`,
    },
    houseArt(shape, true),
  );
});

export const MiniBlock = memo(function MiniBlock({ windows, light }) {
  return frame({ ...BLOCK_SIZE, color: BLOCK_COLOR, light, mini: true }, blockArt(windows));
});

export const MiniPlace = memo(function MiniPlace({ kind, light }) {
  return placeFrame({ kind, light }, true);
});

// --- Ảnh đại diện -----------------------------------------------------------

/** Nhà nhỏ của một người. Để ở đây (ui.jsx xuất lại) cho khỏi nhập vòng. */
export function Avatar({ user, name, status, size = "" }) {
  return (
    <span className={`avatar ${size}`}>
      <MiniHouse
        username={user?.username ?? name ?? ""} color={user?.avatar_color}
        light={status ? lightOf(status) : "unknown"}
      />
      {status && <span className="sr-only">{STATUS_LABEL[status]}</span>}
    </span>
  );
}

export function ConvAvatar({ conv, peer, showStatus, windows }) {
  if (conv.kind === "dm") {
    return <Avatar user={peer} name={conv.name} status={showStatus ? peer?.status : undefined} />;
  }
  return (
    <span className="avatar">
      {conv.kind === "room" ? (
        <MiniPlace kind={placeKind(conv.category)} light="on" />
      ) : (
        // Chưa được cho biết ô cửa thì để tường sáng, ô cửa "không rõ".
        <MiniBlock windows={windows} light={!windows || windows.includes("on") ? "on" : "off"} />
      )}
    </span>
  );
}

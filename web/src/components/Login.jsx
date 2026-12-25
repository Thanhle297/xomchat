import { useEffect, useRef, useState } from "react";
import { createApi } from "../api.js";
import { Scene } from "./Street.jsx";

const api = createApi(null);

// --- Xóm đang ngủ: nhà mẫu cố định, không lấy tên người thật ----------------

const COLORS = [
  "#e76f51", "#f4a261", "#e9c46a", "#2a9d8f", "#264653",
  "#8ab17d", "#6d597a", "#b56576", "#355070", "#43aa8b",
];
const LIGHT_UP_MS = 400;

/** Một mục cùng dạng với streetItems(). */
const sample = (fields) => ({
  label: "", name: "", light: "off", unread: 0, convId: null, username: null, color: null,
  windows: null, place: null, online: null, status: null, typing: false,
  ...fields,
});

// Đủ nhiều để dãy phố phủ hết màn hình 1920px cả khi nhà vẽ cỡ nhỏ nhất;
// màn hình hẹp hơn thì phần thừa bên phải bị cắt.
const HOUSES = Array.from({ length: 26 }, (_, i) => {
  const username = `nha${String(i + 1).padStart(2, "0")}`;
  return sample({ key: username, kind: "friend", username, color: COLORS[(i * 3) % COLORS.length] });
});

const SLEEPING = [
  ...HOUSES.slice(0, 3),
  sample({ key: "tap-the", kind: "group", windows: ["off", "off", "off", "off", "off", "off"] }),
  ...HOUSES.slice(3, 7),
  sample({ key: "cay-da", kind: "room", place: "tree" }),
  ...HOUSES.slice(7, 13),
  sample({ key: "ca-phe", kind: "room", place: "cafe" }),
  ...HOUSES.slice(13),
];

const NARROW = "(max-width: 760px)";

function useNarrow() {
  const [narrow, setNarrow] = useState(() => window.matchMedia(NARROW).matches);
  useEffect(() => {
    const query = window.matchMedia(NARROW);
    const update = () => setNarrow(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return narrow;
}

/** Ngôi nhà ống (không phải tập thể hay quán) đứng gần giữa màn hình nhất. */
function middleHouse(street) {
  const middle = window.innerWidth / 2;
  let best = null;
  street.querySelectorAll(".street-house").forEach((node, i) => {
    if (SLEEPING[i]?.kind !== "friend") return;
    const { left, width } = node.getBoundingClientRect();
    const distance = Math.abs(left + width / 2 - middle);
    if (!best || distance < best.distance) best = { key: SLEEPING[i].key, distance };
  });
  return best?.key ?? null;
}

export default function Login({ notice, onSignIn }) {
  const [mode, setMode] = useState("login");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const registering = mode === "register";
  const [litKey, setLitKey] = useState(null); // nhà vừa sáng khi vào được xóm
  const street = useRef(null);
  const narrow = useNarrow();

  const submit = async (event) => {
    event.preventDefault();
    const form = new FormData(event.target);
    const body = { username: form.get("username").trim(), password: form.get("password") };
    setBusy(true);
    setError("");
    try {
      const { token } = registering
        ? await api.register({ ...body, display_name: form.get("display_name").trim() })
        : await api.login(body);
      const invisible = form.get("invisible") === "on";
      // Đăng nhập ẩn nghĩa là nhà tắt đèn: không thắp nhà nào, vào luôn.
      if (!invisible && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        setLitKey(middleHouse(street.current));
        await new Promise((done) => setTimeout(done, LIGHT_UP_MS));
      }
      onSignIn(token, invisible);
    } catch (failure) {
      setError(failure.message);
      setBusy(false);
    }
  };

  const switchMode = () => {
    setMode(registering ? "login" : "register");
    setError("");
  };

  const houses = litKey
    ? SLEEPING.map((item) => (item.key === litKey ? { ...item, light: "on" } : item))
    : SLEEPING;

  return (
    <main className="login">
      <div className="login-street" ref={street}>
        <Scene
          items={houses} blackout={!litKey} ariaHidden
          scale={narrow ? 0.5 : undefined} height={narrow ? 103 : undefined}
        />
      </div>
      <div className="login-gate">
        <section className="login-brand">
          <h1>XómChat</h1>
          <p>
            Vào xóm để nhắn tin với bạn bè, lập nhóm riêng hoặc ghé các phòng chung.
            Nhà ai sáng đèn là người đó đang có mặt.
          </p>
        </section>
        <form className="login-form" onSubmit={submit}>
          <h2>{registering ? "Tạo tài khoản" : "Đăng nhập"}</h2>
          {notice && !error && <p className="notice">{notice}</p>}
          <label>
            Tên đăng nhập
            <input
              name="username" required autoFocus autoComplete="username"
              autoCapitalize="none" spellCheck="false" maxLength={20}
              {...(registering && { minLength: 3, pattern: "[a-z0-9_]+" })}
              title="3 đến 20 ký tự: chữ thường không dấu, số, dấu gạch dưới"
            />
            {registering && <small>3–20 ký tự: chữ thường không dấu, số, dấu gạch dưới.</small>}
          </label>
          {registering && (
            <label>
              Tên hiển thị
              <input name="display_name" required maxLength={40} autoComplete="name" />
            </label>
          )}
          <label>
            Mật khẩu
            <input
              name="password" type="password" required maxLength={128}
              minLength={registering ? 6 : undefined}
              autoComplete={registering ? "new-password" : "current-password"}
            />
            {registering && <small>Ít nhất 6 ký tự.</small>}
          </label>
          {!registering && (
            <label className="check">
              <input type="checkbox" name="invisible" />
              Đăng nhập ẩn (bạn bè thấy nhà bạn tắt đèn)
            </label>
          )}
          {error && <p className="error" role="alert">{error}</p>}
          <button className="button primary" disabled={busy}>
            {registering ? "Đăng ký" : "Đăng nhập"}
          </button>
          <p>
            {registering ? "Đã có tài khoản?" : "Chưa có tài khoản?"}{" "}
            <button type="button" className="link" onClick={switchMode}>
              {registering ? "Đăng nhập" : "Đăng ký"}
            </button>
          </p>
        </form>
      </div>
    </main>
  );
}

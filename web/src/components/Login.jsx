import { useState } from "react";
import { createApi } from "../api.js";
import { Icon } from "./ui.jsx";

const api = createApi(null);

export default function Login({ notice, onSignIn }) {
  const [mode, setMode] = useState("login");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const registering = mode === "register";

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
      onSignIn(token, form.get("invisible") === "on");
    } catch (failure) {
      setError(failure.message);
      setBusy(false);
    }
  };

  const switchMode = () => {
    setMode(registering ? "login" : "register");
    setError("");
  };

  return (
    <main className="login">
      <section className="login-brand">
        <Icon name="room" size={44} />
        <h1>XómChat</h1>
        <p>Nhắn tin với bạn bè, lập nhóm riêng, hoặc ghé các phòng chung trong xóm.</p>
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
            Đăng nhập ẩn (bạn bè thấy bạn ngoại tuyến)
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
    </main>
  );
}

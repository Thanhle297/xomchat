import { useCallback, useEffect, useState } from "react";
import ChatWindow from "./components/ChatWindow.jsx";
import Login from "./components/Login.jsx";
import Sidebar from "./components/Sidebar.jsx";
import { Icon } from "./components/ui.jsx";
import { useChat } from "./useChat.js";

// sessionStorage tách riêng theo tab: mở hai tab là chat thử được bằng hai tài
// khoản, và đóng tab là hết phiên trên máy dùng chung.
const TOKEN_KEY = "xomchat.token";

export default function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY));
  const [notice, setNotice] = useState("");

  const signIn = useCallback((newToken, invisible) => {
    sessionStorage.setItem(TOKEN_KEY, newToken);
    sessionStorage.setItem("xomchat.status", invisible ? "invisible" : "online");
    setToken(newToken);
  }, []);
  const signOut = useCallback((reason) => {
    sessionStorage.removeItem(TOKEN_KEY);
    setNotice(reason);
    setToken(null);
  }, []);

  if (!token) return <Login notice={notice} onSignIn={signIn} />;
  return <Chat key={token} token={token} onSignedOut={signOut} />;
}

function Chat({ token, onSignedOut }) {
  const chat = useChat(token, onSignedOut);
  const { state, actions, toasts } = chat;
  const conv = state.convs[state.activeId];

  const unread = Object.values(state.convs).reduce((sum, c) => sum + c.unread, 0);
  useEffect(() => {
    document.title = unread ? `(${unread}) XómChat` : "XómChat";
    return () => {
      document.title = "XómChat";
    };
  }, [unread]);

  if (!state.me || !state.loaded) {
    return (
      <div className="splash" role="status">
        {state.connection === "offline"
          ? "Không kết nối được máy chủ. Đang thử lại…"
          : "Đang vào xóm…"}
      </div>
    );
  }

  return (
    <div className={`app ${conv ? "has-conv" : ""}`}>
      {state.connection !== "online" && (
        <div className="offline-bar" role="status">
          Mất kết nối với máy chủ. Đang nối lại…
        </div>
      )}
      <Sidebar state={state} actions={actions} />
      {conv ? (
        <ChatWindow key={conv.id} conv={conv} chat={chat} />
      ) : (
        <main className="empty-main">
          <Icon name="chat" size={40} />
          <h2>Chọn một cuộc trò chuyện</h2>
          <p>Mở tab Bạn bè để tìm người quen, hoặc ghé một phòng trong xóm.</p>
        </main>
      )}
      <div className="toasts" role="status">
        {toasts.map((t) => (
          <div key={t.id} className="toast">
            <span>{t.text}</span>
            {t.convId && state.convs[t.convId] && (
              <button
                type="button"
                className="link"
                onClick={() => {
                  actions.openConv(t.convId);
                  actions.dismissToast(t.id);
                }}
              >
                Mở
              </button>
            )}
            <button
              type="button"
              className="icon-button"
              aria-label="Đóng thông báo"
              onClick={() => actions.dismissToast(t.id)}
            >
              <Icon name="close" size={16} />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

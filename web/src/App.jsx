import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import ChatWindow from "./components/ChatWindow.jsx";
import { drafts } from "./components/Composer.jsx";
import Login from "./components/Login.jsx";
import MyHouse from "./components/MyHouse.jsx";
import Sidebar from "./components/Sidebar.jsx";
import Street, { Scene } from "./components/Street.jsx";
import { Icon } from "./components/ui.jsx";
import { useChat } from "./useChat.js";
import { useRooms } from "./useRooms.js";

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
    drafts.clear(); // người đăng nhập sau không được thấy chữ đang gõ dở
    setNotice(reason);
    setToken(null);
  }, []);

  if (!token) return <Login notice={notice} onSignIn={signIn} />;
  return <Chat key={token} token={token} onSignedOut={signOut} />;
}

// Cùng mốc "điện thoại" với các tệp CSS.
const NARROW = "(max-width: 760px)";
// Đủ rộng để đặt ba danh sách cạnh nhau.
const wideQuery = window.matchMedia("(min-width: 1000px)");

function useWideScreen() {
  return useSyncExternalStore(
    (onChange) => {
      wideQuery.addEventListener("change", onChange);
      return () => wideQuery.removeEventListener("change", onChange);
    },
    () => wideQuery.matches,
  );
}

function Chat({ token, onSignedOut }) {
  const chat = useChat(token, onSignedOut);
  const { state, actions, toasts } = chat;
  const conv = state.convs[state.activeId];
  const { rooms, reload: reloadRooms } = useRooms(state, actions);
  const [tab, setTab] = useState("chats");
  const [searchFocus, setSearchFocus] = useState(0); // tăng lên khi bấm "Mời bạn"
  const [atHome, setAtHome] = useState(false); // đang mở hộp "Nhà mình"
  const wideScreen = useWideScreen();
  const wide = !conv && wideScreen;

  const unread = Object.values(state.convs).reduce((sum, c) => sum + c.unread, 0);
  useEffect(() => {
    document.title = unread ? `(${unread}) XómChat` : "XómChat";
    return () => {
      document.title = "XómChat";
    };
  }, [unread]);

  // Splash dùng cùng cảnh, cùng chiều cao với đầu xóm để lúc vào không bị nhảy.
  if (!state.me || !state.loaded) {
    return (
      <div className="splash">
        <Scene items={[]} blackout />
        <p role="status">
          {state.connection === "offline"
            ? "Không kết nối được máy chủ. Đang thử lại…"
            : "Đang vào xóm…"}
        </p>
      </div>
    );
  }

  const openHouse = (item) => {
    if (item.convId) actions.openConv(item.convId);
    else actions.openDm(item.username).catch((error) => actions.toast(error.message));
  };

  const addFriend = async () => {
    // Điện thoại đang chat thì danh sách bị ẩn: về đầu xóm trước rồi mới đặt con trỏ.
    if (conv && matchMedia(NARROW).matches) await actions.openConv(null);
    setTab("buddies");
    setSearchFocus((n) => n + 1);
  };

  return (
    // blackout ở đây để nhà nhỏ trong danh sách cũng tắt đèn khi mất kết nối.
    <div className={`app ${conv ? "has-conv" : ""} ${state.connection !== "online" ? "blackout" : ""}`}>
      <Street
        state={state} rooms={rooms} signals={chat.signals} mode={conv ? "strip" : "wide"}
        onOpen={openHouse} onMe={() => setAtHome(true)}
        onHome={() => actions.openConv(null)} onAddFriend={addFriend}
      />
      <Sidebar
        state={state} actions={actions} rooms={rooms} reloadRooms={reloadRooms}
        wide={wide} tab={tab} onTab={setTab} searchFocus={searchFocus}
      />
      {conv && <ChatWindow key={conv.id} conv={conv} chat={chat} />}
      {atHome && <MyHouse me={state.me} actions={actions} onClose={() => setAtHome(false)} />}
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

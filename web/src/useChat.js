// Nối REST + WebSocket vào reducer và cung cấp các thao tác cho giao diện.
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { createApi } from "./api.js";
import { ChatSocket } from "./socket.js";
import { play } from "./sound.js";
import { initialState, PAGE_SIZE, reducer } from "./store.js";
import { createSignalGate } from "./street.js";
import { switchScene } from "./transition.js";

const STATUS_KEY = "xomchat.status";
const TYPING_TTL = 5000; // ẩn "đang gõ" nếu người kia im lặng quá lâu
const TOAST_TTL = 6000;
const SIGNAL_LIMIT = 10;

/** Thêm tín hiệu vào hàng đợi, chỉ giữ `limit` cái gần nhất. */
export function queueSignal(list, signal, limit = SIGNAL_LIMIT) {
  return [...list, signal].slice(-limit);
}

/** Các tín hiệu mới hơn số thứ tự đã xử lý. */
export function signalsAfter(list, seq) {
  return list.filter((signal) => signal.seq > seq);
}

export function useChat(token, onSignedOut) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const [toasts, setToasts] = useState([]);
  const [shake, setShake] = useState({ convId: null, count: 0 });
  const [visible, setVisible] = useState(!document.hidden);
  const [signals, setSignals] = useState([]); // các tin vừa đi qua dây, cho dãy phố

  const live = useRef(state); // trạng thái mới nhất cho các hàm gọi trễ
  live.current = state;
  const socketRef = useRef(null);
  const timers = useRef({ typing: {}, lookedUp: new Set(), refresh: 0 });

  const api = useMemo(
    () => createApi(token, () => onSignedOut("Phiên đăng nhập đã hết hạn.")),
    [token, onSignedOut],
  );

  const toast = useCallback((text, convId = null) => {
    const id = crypto.randomUUID?.() ?? String(Math.random());
    setToasts((list) => [...list.slice(-3), { id, text, convId }]);
    setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), TOAST_TTL);
  }, []);

  const gateRef = useRef(null);
  gateRef.current ??= createSignalGate();
  const emitSignal = useCallback((message) => {
    const next = gateRef.current(message);
    if (next) setSignals((list) => queueSignal(list, next));
  }, []);

  /** Hội thoại người dùng thực sự đang nhìn thấy. */
  const readingId = () => (document.hidden ? null : live.current.activeId);

  const loadConvs = useCallback(async () => {
    const list = await api.conversations();
    dispatch({ type: "convs", list, reading: readingId() });
  }, [api]);

  const loadHistory = useCallback(
    async (convId, beforeId) => {
      const messages = await api.history(convId, PAGE_SIZE, beforeId);
      dispatch({ type: "history", convId, messages, older: Boolean(beforeId) });
    },
    [api],
  );

  // --- Kết nối và sự kiện -------------------------------------------------
  useEffect(() => {
    let active = true;
    let retry;
    const refs = timers.current;

    /** Tải (lại) mọi thứ sau mỗi lần nối, để bù các sự kiện bị lỡ. */
    async function sync() {
      try {
        const wanted = sessionStorage.getItem(STATUS_KEY);
        // Máy chủ bỏ qua `status=invisible` ở URL khi tài khoản còn một kết nối
        // khác (tab khác, hoặc kết nối cũ chưa kịp đóng), nên đặt lại cho chắc.
        if (wanted && wanted !== "online") {
          await socket.request("presence.set", { status: wanted });
        }
        const [me, buddies] = await Promise.all([api.me(), api.buddies()]);
        if (!active) return;
        dispatch({ type: "me", user: me });
        dispatch({ type: "buddies", data: buddies });
        await loadConvs();
        const opened = Object.keys(live.current.threads).map(Number);
        await Promise.all(opened.map((id) => loadHistory(id)));
      } catch {
        // Mất kết nối thì lần nối sau sẽ tải lại; lỗi khác thì tự thử lại.
        if (active && socket.ws?.readyState === 1) retry = setTimeout(sync, 3000);
      }
    }

    /** Nhiều sự kiện dồn dập (phòng đông) chỉ gây một lần tải lại. */
    function refreshSoon() {
      clearTimeout(refs.refresh);
      refs.refresh = setTimeout(() => loadConvs().catch(() => {}), 800);
    }

    function onEvent(type, data) {
      const now = live.current;
      const nameOf = (name) => now.people[name]?.display_name ?? name;
      dispatch({ type, data, reading: readingId() });

      if (type === "msg.new") {
        const { message } = data;
        // BUZZ cũng phát từ đây (cả người gửi lẫn người nhận đều có msg.new),
        // nên không phát ở sự kiện `buzz` để khỏi trùng.
        emitSignal(message);
        const conv = now.convs[message.conv_id];
        if (!conv || message.kind === "system") refreshSoon();
        const fromOther = message.sender && message.sender !== now.me?.username;
        if (fromOther && message.kind === "text" && readingId() !== message.conv_id) {
          play("message");
        }
      } else if (type === "typing") {
        const key = `${data.conv_id}/${data.username}`;
        clearTimeout(refs.typing[key]);
        if (data.is_typing) {
          refs.typing[key] = setTimeout(() => {
            dispatch({ type, data: { ...data, is_typing: false } });
          }, TYPING_TTL);
        }
      } else if (type === "buzz") {
        play("buzz");
        setShake((s) => ({ convId: data.conv_id, count: s.count + 1 }));
        if (readingId() !== data.conv_id) {
          toast(`${nameOf(data.from)} vừa BUZZ bạn!`, data.conv_id);
        }
      } else if (type === "buddy.request") {
        toast(`${data.from.display_name} muốn kết bạn với bạn.`);
      }
    }

    const socket = new ChatSocket({
      url: () => {
        const query = new URLSearchParams({ token });
        if (sessionStorage.getItem(STATUS_KEY) === "invisible") {
          query.set("status", "invisible");
        }
        const scheme = location.protocol === "https:" ? "wss" : "ws";
        return `${scheme}://${location.host}/ws?${query}`;
      },
      onEvent: (type, data) => active && onEvent(type, data),
      onState: (value) => {
        if (!active) return;
        dispatch({ type: "connection", value });
        if (value === "online") sync();
      },
      onUnauthorized: () => onSignedOut("Phiên đăng nhập đã kết thúc."),
    });
    socketRef.current = socket;
    socket.connect();
    return () => {
      active = false;
      clearTimeout(retry);
      clearTimeout(refs.refresh);
      Object.values(refs.typing).forEach(clearTimeout);
      socket.stop();
    };
  }, [api, token, loadConvs, loadHistory, onSignedOut, toast, emitSignal]);

  useEffect(() => {
    const update = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);

  // --- Đánh dấu đã đọc ----------------------------------------------------
  const activeConv = state.convs[state.activeId];
  const lastId = activeConv?.last_message?.id;
  const lastIsMine = activeConv?.last_message?.sender === state.me?.username;
  useEffect(() => {
    if (!state.activeId || !visible) return undefined;
    dispatch({ type: "read", id: state.activeId });
    if (!lastId || lastIsMine) return undefined; // máy chủ tự tính tin của mình
    const timer = setTimeout(() => {
      api.markRead(state.activeId, lastId).catch(() => {});
    }, 300);
    return () => clearTimeout(timer);
  }, [api, state.activeId, lastId, lastIsMine, visible]);

  // --- Tra tên người chưa biết ---------------------------------------------
  // Hội thoại chỉ có username. Người không phải bạn bè được tra bằng API tìm
  // kiếm; không thấy thì giao diện hiện luôn username.
  const thread = state.threads[state.activeId];
  useEffect(() => {
    if (!activeConv || !thread?.loaded) return;
    const { lookedUp } = timers.current;
    const names = new Set([
      ...activeConv.members,
      ...thread.items.map((m) => m.sender).filter(Boolean),
    ]);
    const unknown = [...names]
      .filter((name) => !live.current.people[name] && !lookedUp.has(name))
      .slice(0, 20);
    unknown.forEach(async (name) => {
      lookedUp.add(name);
      const found = await api.searchUsers(name).catch(() => []);
      const user = found.find((u) => u.username === name);
      if (user) dispatch({ type: "people", users: [user] });
    });
  }, [api, activeConv, thread]);

  // --- Thao tác -------------------------------------------------------------
  const actions = useMemo(() => {
    const showConv = (conversation) => {
      dispatch({ type: "conv.update", data: { conversation }, reading: conversation.id });
      return openConv(conversation.id);
    };

    async function openConv(id) {
      const known = live.current.threads[id]?.loaded;
      const isRoom = live.current.convs[id]?.kind === "room";
      const open = () => dispatch({ type: "open", id });
      // Chỉ chuyển cảnh giữa đầu xóm và đang chat; đổi cuộc chat thì đổi ngay.
      if ((live.current.activeId === null) !== (id === null)) await switchScene(open);
      else open();
      if (id === null) return;
      try {
        if (isRoom) {
          // Vào lại phòng đã tham gia không đổi gì, chỉ trả danh sách thành viên.
          const { members } = await api.joinRoom(id);
          dispatch({ type: "people", users: members });
        }
        if (!known) await loadHistory(id);
      } catch (error) {
        toast(error.message);
      }
    }

    async function send(convId, text, clientMsgId) {
      const client_msg_id =
        clientMsgId ?? `c-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      dispatch({
        type: "pending",
        message: {
          conv_id: convId, sender: live.current.me.username, kind: "text", text,
          created_at: new Date().toISOString(), client_msg_id,
        },
      });
      try {
        const data = await socketRef.current.request("msg.send", {
          conv_id: convId, text, client_msg_id,
        });
        dispatch({ type: "msg.new", data, reading: readingId() });
        emitSignal(data.message);
      } catch (error) {
        dispatch({
          type: "failed", convId, clientMsgId: client_msg_id, error: error.message,
        });
      }
    }

    return {
      api,
      toast,
      openConv,
      send,
      dismissToast: (id) => setToasts((list) => list.filter((t) => t.id !== id)),
      discard: (convId, clientMsgId) => dispatch({ type: "discard", convId, clientMsgId }),
      loadOlder: (convId) => {
        const first = live.current.threads[convId].items.find((m) => m.id);
        return loadHistory(convId, first?.id);
      },
      typing: (convId, isTyping) => {
        socketRef.current
          .request("typing", { conv_id: convId, is_typing: isTyping })
          .catch(() => {}); // chỉ là gợi ý, lỡ cũng không sao
      },
      buzz: (convId) => socketRef.current.request("buzz", { conv_id: convId }),

      openDm: async (username) => showConv(await api.openDm(username)),
      createGroup: async (name, members) => showConv(await api.createGroup(name, members)),
      createRoom: async (body) => showConv(await api.createRoom(body)),
      joinRoom: async (id) => {
        const { conversation, members } = await api.joinRoom(id);
        dispatch({ type: "people", users: members });
        return showConv(conversation);
      },
      invite: async (id, username) => {
        const conversation = await api.invite(id, username);
        dispatch({ type: "conv.update", data: { conversation }, reading: id });
      },
      leave: async (conv) => {
        await (conv.kind === "room" ? api.leaveRoom(conv.id) : api.leaveGroup(conv.id));
        dispatch({ type: "conv.removed", data: { conv_id: conv.id } });
      },

      requestBuddy: async (name) =>
        dispatch({ type: "buddies", data: await api.requestBuddy(name) }),
      acceptBuddy: async (name) =>
        dispatch({ type: "buddies", data: await api.acceptBuddy(name) }),
      declineBuddy: async (name) =>
        dispatch({ type: "buddies", data: await api.declineBuddy(name) }),
      removeBuddy: async (name) => {
        await api.removeBuddy(name);
        dispatch({ type: "buddy.update", data: { removed: name } });
      },

      setStatus: async (status) => {
        const { user } = await socketRef.current.request("presence.set", { status });
        sessionStorage.setItem(STATUS_KEY, status);
        dispatch({ type: "me", user });
      },
      updateMe: async (body) =>
        dispatch({ type: "me", user: await api.updateMe(body) }),
      logout: async () => {
        await api.logout().catch(() => {}); // máy chủ tắt thì vẫn thoát ở máy này
        onSignedOut("");
      },
    };
  }, [api, loadHistory, onSignedOut, toast, emitSignal]);

  return { state, actions, toasts, shake, signals };
}

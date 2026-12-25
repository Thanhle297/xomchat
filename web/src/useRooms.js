// Danh sách phòng công khai (REST), dùng chung cho dãy phố và thanh bên.
import { useCallback, useEffect, useRef, useState } from "react";

export function useRooms(state, actions) {
  const [rooms, setRooms] = useState(null);
  const { api, toast } = actions;
  const online = state.connection === "online";
  const connected = useRef(online); // để yêu cầu đang dở biết đã mất mạng
  connected.current = online;

  const sent = useRef(0); // số thứ tự yêu cầu mới nhất đã gửi
  const answered = useRef(0); // yêu cầu mới nhất đã có trả lời
  const failing = useRef(false); // đã báo lỗi và chưa lần nào thành công lại

  const reload = useCallback(() => {
    const seq = ++sent.current;
    /** Trả lời của yêu cầu cũ về sau yêu cầu mới hơn thì bỏ. */
    const stale = () => {
      if (seq < answered.current) return true;
      answered.current = seq;
      return false;
    };
    return api.rooms().then(
      (list) => {
        if (stale()) return;
        failing.current = false;
        setRooms(list);
      },
      (error) => {
        if (stale() || !connected.current || failing.current) return;
        failing.current = true;
        toast(error.message);
      },
    );
  }, [api, toast]);
  // Có người vào hoặc rời một phòng mình tham gia thì đếm lại ngay.
  const joined = Object.values(state.convs)
    .filter((c) => c.kind === "room")
    .map((c) => `${c.id}:${c.members.length}`)
    .join();
  useEffect(() => {
    if (!online) return undefined; // mất mạng thì thôi hỏi, nối lại sẽ tải ngay
    reload();
    const timer = setInterval(reload, 15_000); // số người trực tuyến không có sự kiện đẩy
    return () => clearInterval(timer);
  }, [online, reload, joined]);

  return { rooms, reload };
}

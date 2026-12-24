// Lớp gọi REST của máy chủ (docs/PROTOCOL.md, mục 3).

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function createApi(token, onUnauthorized = () => {}) {
  async function call(method, path, body) {
    const headers = {};
    if (token) headers.Authorization = `Bearer ${token}`;
    if (body !== undefined) headers["Content-Type"] = "application/json";

    let response;
    try {
      response = await fetch(`/api${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new ApiError(0, "network", "Không kết nối được máy chủ. Hãy thử lại.");
    }
    if (response.status === 204) return null;

    const data = await response.json().catch(() => null);
    if (!response.ok) {
      if (response.status === 401 && token) onUnauthorized();
      const detail = data?.detail ?? {};
      throw new ApiError(
        response.status,
        detail.code ?? "internal",
        detail.message ?? "Máy chủ đang gặp lỗi. Hãy thử lại sau.",
      );
    }
    return data;
  }

  const user = encodeURIComponent;
  return {
    register: (body) => call("POST", "/auth/register", body),
    login: (body) => call("POST", "/auth/login", body),
    logout: () => call("POST", "/auth/logout"),

    me: () => call("GET", "/me"),
    updateMe: (body) => call("PATCH", "/me", body),
    searchUsers: (q) => call("GET", `/users?q=${encodeURIComponent(q)}`),

    buddies: () => call("GET", "/buddies"),
    requestBuddy: (name) => call("POST", "/buddies/requests", { username: name }),
    acceptBuddy: (name) => call("POST", `/buddies/requests/${user(name)}/accept`),
    declineBuddy: (name) => call("POST", `/buddies/requests/${user(name)}/decline`),
    removeBuddy: (name) => call("DELETE", `/buddies/${user(name)}`),

    conversations: () => call("GET", "/conversations"),
    openDm: (name) => call("POST", "/conversations/dm", { username: name }),
    history: (id, limit, beforeId) =>
      call(
        "GET",
        `/conversations/${id}/messages?limit=${limit}` +
          (beforeId ? `&before_id=${beforeId}` : ""),
      ),
    markRead: (id, lastId) =>
      call("POST", `/conversations/${id}/read`, { last_id: lastId }),

    createGroup: (name, members) => call("POST", "/groups", { name, members }),
    invite: (id, name) => call("POST", `/groups/${id}/members`, { username: name }),
    leaveGroup: (id) => call("DELETE", `/groups/${id}/members/me`),

    rooms: () => call("GET", "/rooms"),
    createRoom: (body) => call("POST", "/rooms", body),
    joinRoom: (id) => call("POST", `/rooms/${id}/join`),
    leaveRoom: (id) => call("POST", `/rooms/${id}/leave`),
  };
}

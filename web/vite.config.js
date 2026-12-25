import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Khi phát triển, Vite chuyển tiếp /api và /ws sang máy chủ FastAPI nên trình
// duyệt chỉ thấy một địa chỉ duy nhất (giống lúc chạy bản build bằng --static).
const server = process.env.XOMCHAT_SERVER ?? "http://127.0.0.1:8765";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": server,
      "/ws": { target: server, ws: true },
    },
  },
});

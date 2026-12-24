import { expect, it } from "vitest";
import { formatDay, initial, parseText, textOn } from "../src/format.js";

it("đổi biểu tượng đứng riêng, không đụng vào mã nguồn", () => {
  expect(parseText("Chào Bình :)")).toEqual([{ type: "text", value: "Chào Bình 🙂" }]);
  expect(parseText("d = {a:D}\n  x")).toEqual([{ type: "text", value: "d = {a:D}\n  x" }]);
  expect(parseText("constructor")).toEqual([{ type: "text", value: "constructor" }]);
});

it("chỉ http và https thành liên kết, bỏ dấu câu ở cuối", () => {
  expect(parseText("xem https://a.vn/b.")).toEqual([
    { type: "text", value: "xem " },
    { type: "link", value: "https://a.vn/b" },
    { type: "text", value: "." },
  ]);
  expect(parseText("javascript:alert(1)")[0].type).toBe("text");
});

it("chữ cái đại diện lấy từ tên, không phải họ", () => {
  expect(initial("Nguyễn Ánh")).toBe("Á");
});

it("chọn màu chữ đủ tương phản", () => {
  expect(textOn("#e9c46a")).toBe("#10201f");
  expect(textOn("#264653")).toBe("#ffffff");
});

it("ngày tương đối", () => {
  const now = new Date(2026, 11, 24, 9);
  expect(formatDay(new Date(2026, 11, 24, 1), now)).toBe("Hôm nay");
  expect(formatDay(new Date(2026, 11, 23, 23), now)).toBe("Hôm qua");
});

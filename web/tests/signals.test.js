import { describe, expect, it } from "vitest";
import { queueSignal, signalsAfter } from "../src/useChat.js";

const signal = (seq) => ({ seq });

describe("hàng đợi tín hiệu", () => {
  it("hai tin đến sát nhau đều còn trong hàng đợi và được xử lý đúng thứ tự", () => {
    const list = queueSignal(queueSignal([signal(1)], signal(2)), signal(3));
    expect(signalsAfter(list, 1)).toEqual([signal(2), signal(3)]);
    expect(signalsAfter(list, 3)).toEqual([]);
  });

  it("chỉ giữ 10 tín hiệu gần nhất", () => {
    let list = [];
    for (let seq = 1; seq <= 14; seq += 1) list = queueSignal(list, signal(seq));
    expect(list.map((s) => s.seq)).toEqual([5, 6, 7, 8, 9, 10, 11, 12, 13, 14]);
  });
});

import { describe, expect, it } from "vitest";
import { createDraftStore } from "../src/components/Composer.jsx";

describe("kho bản nháp", () => {
  it("giữ riêng theo tài khoản và hội thoại", () => {
    const drafts = createDraftStore();
    drafts.set("an", 1, "chữ của An");
    drafts.set("an", 2, "việc khác");
    expect(drafts.get("an", 1)).toBe("chữ của An");
    expect(drafts.get("an", 2)).toBe("việc khác");
    expect(drafts.get("lan", 1)).toBe("");
  });

  it("bỏ bản nháp rỗng và xoá hết khi đăng xuất", () => {
    const drafts = createDraftStore();
    drafts.set("an", 1, "dở dang");
    drafts.set("an", 1, "");
    expect(drafts.get("an", 1)).toBe("");
    drafts.set("an", 2, "bí mật");
    drafts.clear();
    expect(drafts.get("an", 2)).toBe("");
  });
});

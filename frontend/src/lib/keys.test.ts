import { describe, expect, it } from "vitest";
import { isTyping } from "./keys";

describe("isTyping", () => {
  it("is true only inside text controls", () => {
    const input = document.createElement("input");
    const div = document.createElement("div");
    expect(isTyping({ target: input } as unknown as KeyboardEvent)).toBe(true);
    expect(isTyping({ target: div } as unknown as KeyboardEvent)).toBe(false);
  });
});

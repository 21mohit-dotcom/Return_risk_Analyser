import { describe, expect, it } from "vitest";
import { driftTone, formatMs, formatPsi, healthTone, psiWidth, shortRoute } from "./health";

describe("health helpers", () => {
  it("formats durations for people", () => {
    expect(formatMs(73.4)).toBe("73 ms");
    expect(formatMs(1840)).toBe("1.8 s");
    expect(formatMs(null)).toBe("n/a");
  });

  it("drops the shared API prefix from routes", () => {
    expect(shortRoute("/api/v1/customers/{customer_id}")).toBe("/customers/{customer_id}");
    expect(shortRoute("unmatched")).toBe("unmatched");
  });

  it("maps statuses to tones", () => {
    expect(healthTone("problem")).toBe("bad");
    expect(healthTone("idle")).toBe("neutral");
    expect(driftTone("watch")).toBe("warn");
    expect(driftTone("not_enough_data")).toBe("neutral");
  });

  it("never rounds a PSI up across a threshold", () => {
    expect(formatPsi(0.2498)).toBe("0.249");
    expect(formatPsi(0.7)).toBe("0.700");
  });

  it("caps PSI bars", () => {
    expect(psiWidth(0)).toBe(2);
    expect(psiWidth(0.25)).toBe(50);
    expect(psiWidth(3)).toBe(100);
  });
});

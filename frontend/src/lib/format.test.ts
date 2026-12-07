import { describe, expect, it } from "vitest";
import { errorMessage, withQuery } from "../api/client";
import { formatDate, formatMoney, formatPercent, humanize, parseUtc, readableReason, titleCase } from "./format";

describe("format", () => {
  it("shows reais with two decimals", () => {
    expect(formatMoney(839.61)).toBe("R$839.61");
    expect(formatMoney(1234.5)).toBe("R$1,234.50");
  });

  it("treats timestamps without a zone as UTC", () => {
    expect(parseUtc("2018-06-11T00:38:20").toISOString()).toBe("2018-06-11T00:38:20.000Z");
    expect(formatDate("2018-06-11T00:38:20")).toBe("11 Jun 2018");
  });

  it("turns codes into words", () => {
    expect(humanize("furniture_decor")).toBe("Furniture decor");
    expect(humanize(null)).toBe("Unknown");
    expect(readableReason("stated reason: size_issue")).toBe("Stated reason: size issue");
  });

  it("prints n/a for a missing percentage", () => {
    expect(formatPercent(null)).toBe("n/a");
    expect(formatPercent(0.4567, 1)).toBe("45.7%");
  });
});

describe("api client helpers", () => {
  it("drops empty query values", () => {
    expect(withQuery("/review-queue", { status: "open", category: undefined, min_score: "" })).toBe(
      "/review-queue?status=open",
    );
  });

  it("reads FastAPI error bodies", () => {
    expect(errorMessage(409, { detail: "Case already decided." })).toBe("Case already decided.");
    expect(errorMessage(422, { detail: [{ loc: ["body", "customer_id"], msg: "must be > 0" }] })).toBe(
      "customer_id: must be > 0",
    );
    expect(errorMessage(500, null)).toMatch(/API had a problem/);
  });
});

describe("titleCase", () => {
  it("capitalises every word of a city", () => {
    expect(titleCase("ribeirao preto")).toBe("Ribeirao Preto");
  });
});

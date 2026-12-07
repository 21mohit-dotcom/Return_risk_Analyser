import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { FacetBar } from "./FacetBar";

const counts = {
  cases: 10,
  refund_amount: 1000,
  by_category: [{ key: "fashion", cases: 6, refund_amount: 600 }, { key: "home", cases: 4, refund_amount: 400 }],
  by_reason: [{ key: "size_issue", cases: 10, refund_amount: 1000 }],
  by_score: [{ key: "90-100", cases: 10, refund_amount: 1000 }],
};

describe("FacetBar", () => {
  it("shows counts and toggles a slice on and off", async () => {
    const onCategory = vi.fn();
    const { rerender } = render(
      <FacetBar counts={counts} onCategory={onCategory} onReason={vi.fn()} onScoreRange={vi.fn()} />,
    );
    const fashion = screen.getByRole("button", { name: /Fashion/ });
    expect(fashion).toHaveTextContent("Fashion6");
    await userEvent.click(fashion);
    expect(onCategory).toHaveBeenLastCalledWith("fashion");

    rerender(
      <FacetBar counts={counts} category="fashion" onCategory={onCategory} onReason={vi.fn()} onScoreRange={vi.fn()} />,
    );
    expect(screen.getByRole("button", { name: /Fashion/ })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: /Fashion/ }));
    expect(onCategory).toHaveBeenLastCalledWith(null);
  });
});

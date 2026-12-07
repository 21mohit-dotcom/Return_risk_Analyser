import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Comparison } from "../api/types";
import { ModelComparisonTable } from "./ModelComparison";

const data: Comparison = {
  return_id: 1,
  note: null,
  opinions: [
    { model: "CatBoost", fraud_probability: 0.39, score: 78, band: "high", would_hold: true, threshold: 0.2, test_pr_auc: 0.69, is_production: true },
    { model: "Logistic regression", fraud_probability: 0.00001, score: 0, band: "low", would_hold: false, threshold: 0.3, test_pr_auc: 0.62, is_production: false },
    { model: "Rule baseline", fraud_probability: null, score: 70, band: "medium", would_hold: false, threshold: null, test_pr_auc: 0.36, is_production: false },
  ],
};

describe("ModelComparisonTable", () => {
  it("counts the models that would hold and marks the production model", () => {
    render(<ModelComparisonTable data={data} />);
    expect(screen.getByText(/would hold this return/)).toHaveTextContent("1 of 3 would hold this return.");
    expect(screen.getByText("In production")).toBeInTheDocument();
    expect(screen.getByText("<0.1%")).toBeInTheDocument();
    expect(screen.getByText("Points, not a probability")).toBeInTheDocument();
  });

  it("explains an empty comparison", () => {
    render(<ModelComparisonTable data={{ return_id: 1, opinions: [], note: "Run the setup again." }} />);
    expect(screen.getByText("Run the setup again.")).toBeInTheDocument();
  });
});

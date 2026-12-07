import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ScoreChip } from "./ui";

describe("ScoreChip", () => {
  it("shows the number and the band word, not colour alone", () => {
    render(<ScoreChip score={87} band="high" />);
    expect(screen.getByText("87")).toBeInTheDocument();
    expect(screen.getByText("High")).toBeInTheDocument();
  });

  it("says when a customer was never scored", () => {
    render(<ScoreChip score={null} band={null} />);
    expect(screen.getByText("Not scored")).toBeInTheDocument();
  });
});

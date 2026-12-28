// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import UsageBlocks from "./UsageBlocks";
import type { UsageBlockData } from "@/services/UsageService";

afterEach(cleanup);

const block = (
  id: UsageBlockData["id"],
  goMissing?: UsageBlockData["goMissing"]
): UsageBlockData => ({
  id,
  connection: "oc",
  title: "OpenCode",
  stale: false,
  rows: [],
  goMissing,
});

describe("UsageBlocks", () => {
  it("hints at the Console login only when that is what is missing", () => {
    render(<UsageBlocks blocks={[block("stats", "console")]} />);
    expect(screen.getByText(/connect OpenCode to the Console/i)).toBeTruthy();
    expect(screen.queryByText(/No Go plan/)).toBeNull();
  });

  it("says there is no Go plan when the Console answers and the plan is missing", () => {
    render(<UsageBlocks blocks={[block("stats", "plan")]} />);
    expect(screen.getByText(/No Go plan/)).toBeTruthy();
    expect(screen.queryByText(/connect OpenCode to the Console/i)).toBeNull();
  });

  it("says nothing when the call told us nothing, and nothing under the windows", () => {
    render(<UsageBlocks blocks={[block("stats")]} />);
    expect(screen.queryByText(/No Go plan/)).toBeNull();
    expect(screen.queryByText(/connect OpenCode to the Console/i)).toBeNull();
    cleanup();
    render(<UsageBlocks blocks={[block("windows", "console")]} />);
    expect(screen.queryByText(/connect OpenCode to the Console/i)).toBeNull();
  });
});

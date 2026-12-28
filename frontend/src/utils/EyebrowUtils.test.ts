import { describe, expect, it } from "vitest";
import type { RepoInfo } from "@/globals/ts/types/DataInterfaces";
import { eyebrowParts, homeBranch } from "./EyebrowUtils";

const repo = (branch: string): RepoInfo => ({
  path: branch,
  branch,
  default_branch: "main",
  dirty: false,
});

describe("home eyebrow", () => {
  it("uses the common branch", () => {
    expect(homeBranch([repo("main"), repo("main")])).toBe("main");
  });

  it("prefers the repo that is off main", () => {
    expect(homeBranch([repo("main"), repo("feat/S-00033-ui-v2")])).toBe(
      "feat/S-00033-ui-v2"
    );
  });

  it("has no branch without repos", () => {
    expect(homeBranch([])).toBeNull();
  });

  it("builds the parts and pluralises", () => {
    expect(eyebrowParts("chassis", "main", 0)).toEqual(["chassis", "main"]);
    expect(eyebrowParts("chassis", "main", 1).at(-1)).toBe(
      "1 session needs you"
    );
    expect(eyebrowParts("chassis", null, 2)).toEqual([
      "chassis",
      "2 sessions need you",
    ]);
  });
});

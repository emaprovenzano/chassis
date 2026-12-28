// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchBranches, fetchDiff, fetchRepos } from "@/api/FilesApi";
import type { DiffResponse } from "@/globals/ts/types/ResInterfaces";
import { pickOption } from "@/testing/select";
import RepoDiffView from "./RepoDiffView";

vi.mock("@/api/FilesApi", () => ({
  fetchBranches: vi.fn(),
  fetchDiff: vi.fn(),
  fetchRepos: vi.fn(),
}));

const DIFF_TEXT = `diff --git a/a.txt b/a.txt
index 1..2 100644
--- a/a.txt
+++ b/a.txt
@@ -1 +1,2 @@
 one
+two
`;

function response(overrides: Partial<DiffResponse> = {}): DiffResponse {
  return {
    repo: "proj-be",
    base: "HEAD",
    head: null,
    diff: DIFF_TEXT,
    truncated: false,
    files: [{ path: "a.txt", added: 1, deleted: 0 }],
    ...overrides,
  };
}

beforeEach(() => {
  vi.mocked(fetchRepos)
    .mockReset()
    .mockResolvedValue([
      {
        path: "proj-be",
        branch: "main",
        default_branch: "main",
        dirty: true,
      },
      {
        path: "proj-fe",
        branch: "feat/x",
        default_branch: "master",
        dirty: false,
      },
    ]);
  vi.mocked(fetchBranches)
    .mockReset()
    .mockResolvedValue({
      repo: "proj-be",
      current: "main",
      branches: ["feat/x", "main"],
    });
  vi.mocked(fetchDiff).mockReset().mockResolvedValue(response());
});

afterEach(() => {
  cleanup();
});

describe("RepoDiffView", () => {
  it("shows the working tree diff of the first repo with counts and colored lines", async () => {
    render(<RepoDiffView onClose={vi.fn()} />);

    expect(await screen.findByText("a.txt")).toBeTruthy();
    expect(fetchDiff).toHaveBeenCalledWith("proj-be", "", "");
    expect(screen.getByText("1 file", { exact: false })).toBeTruthy();
    expect(document.querySelector(".diff-add")?.textContent).toContain("two");
  });

  it("lists the changed files with +/- and shows the diff of the picked one", async () => {
    vi.mocked(fetchDiff).mockResolvedValue(
      response({
        diff: `${DIFF_TEXT}diff --git a/b.txt b/b.txt
--- a/b.txt
+++ b/b.txt
@@ -1 +1 @@
-old
+new
`,
        files: [
          { path: "a.txt", added: 1, deleted: 0 },
          { path: "b.txt", added: 1, deleted: 1 },
        ],
      })
    );
    render(<RepoDiffView onClose={vi.fn()} />);

    const list = await screen.findByRole("list", { name: "Changed files" });
    expect(list.textContent).toContain("+1");
    expect(list.textContent).toContain("−1");
    expect(document.querySelector(".diff-add")?.textContent).toContain("two");

    fireEvent.click(screen.getByTitle("b.txt"));
    expect(document.querySelector(".diff-del")?.textContent).toContain("old");
  });

  it("opens on a given repo and branch and compares against the repo's default branch", async () => {
    vi.mocked(fetchDiff).mockResolvedValue(
      response({ base: "master", head: "feat/x" })
    );
    render(<RepoDiffView repo="proj-fe" head="feat/x" onClose={vi.fn()} />);

    await waitFor(() =>
      expect(fetchDiff).toHaveBeenCalledWith("proj-fe", "", "feat/x")
    );
    await waitFor(() =>
      expect(screen.getByLabelText("Base").textContent).toBe("master")
    );
  });

  it('names the root repo by the project folder, never "."', async () => {
    vi.mocked(fetchRepos).mockResolvedValue([
      { path: ".", branch: "main", default_branch: "main", dirty: false },
    ]);
    vi.mocked(fetchDiff).mockResolvedValue(response({ repo: "." }));
    render(<RepoDiffView rootName="my-project" onClose={vi.fn()} />);

    await screen.findByText("a.txt");
    expect(screen.getByLabelText("Repository").textContent).toBe("my-project");
  });

  it("reloads when the compared branch changes", async () => {
    render(<RepoDiffView onClose={vi.fn()} />);
    await screen.findByText("a.txt");

    pickOption("Compare", "feat/x");

    await waitFor(() =>
      expect(fetchDiff).toHaveBeenCalledWith("proj-be", "", "feat/x")
    );
  });

  it("says so when there are no changes and reports errors", async () => {
    vi.mocked(fetchDiff).mockResolvedValueOnce(
      response({ diff: "", files: [] })
    );
    const { unmount } = render(<RepoDiffView onClose={vi.fn()} />);
    expect(await screen.findByText("Working tree is clean.")).toBeTruthy();
    unmount();

    vi.mocked(fetchDiff).mockRejectedValueOnce(new Error("git diff failed"));
    render(<RepoDiffView onClose={vi.fn()} />);
    expect(await screen.findByText("git diff failed")).toBeTruthy();
  });
});

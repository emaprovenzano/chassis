// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import RepoCard from "./RepoCard";

const REPOS = [
  {
    path: "chassis",
    branch: "feature/x",
    default_branch: "master",
    dirty: true,
  },
  { path: ".chassis", branch: "main", default_branch: "main", dirty: false },
];
const CHANGES = {
  chassis: { added: 75, deleted: 2 },
  ".chassis": { added: 0, deleted: 0 },
};

afterEach(cleanup);

describe("RepoCard", () => {
  it("shows each repo with its branch and the changes vs its default one, and opens the diff of a branch", () => {
    const onOpenDiff = vi.fn();
    render(
      <RepoCard
        repos={REPOS}
        changes={CHANGES}
        rootName="demo"
        onOpenDiff={onOpenDiff}
      />
    );

    expect(screen.getByText("feature/x")).toBeTruthy();
    expect(screen.getByText("+75")).toBeTruthy();
    expect(screen.getByText("−2")).toBeTruthy();
    expect(screen.getByText("No changes")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Changes vs master/ }));
    expect(onOpenDiff).toHaveBeenCalledWith("chassis", "feature/x");
  });

  it("calls a repo that is the project root by the folder name, never by a dot", () => {
    render(
      <RepoCard
        repos={[
          { path: ".", branch: "main", default_branch: "main", dirty: true },
        ]}
        changes={{ ".": { added: 3, deleted: 1 } }}
        rootName="demo"
        onOpenDiff={vi.fn()}
      />
    );
    expect(screen.getByText("demo")).toBeTruthy();
    expect(screen.queryByText(".")).toBeNull();
    expect(screen.getByText("+3")).toBeTruthy();
  });

  it("shows no changes for a clean repo on the base branch", () => {
    render(
      <RepoCard
        repos={[
          { path: ".", branch: "main", default_branch: "main", dirty: false },
        ]}
        changes={{ ".": { added: 0, deleted: 0 } }}
        rootName="demo"
        onOpenDiff={vi.fn()}
      />
    );
    expect(screen.getByText("No changes")).toBeTruthy();
  });

  it("shows a repo with no commit yet with its branch, and nothing to open", () => {
    render(
      <RepoCard
        repos={[
          {
            path: "demo2",
            branch: "main",
            default_branch: "main",
            dirty: true,
            empty: true,
          },
        ]}
        changes={{}}
        rootName="demo"
        onOpenDiff={vi.fn()}
      />
    );
    expect(screen.getByText("main · no commits")).toBeTruthy();
    expect(screen.queryByText("No changes")).toBeNull();
    expect(
      screen.queryByRole("button", { name: /Changes vs main/ })
    ).toBeNull();
  });

  it("shows nothing for a project without repos", () => {
    const { container } = render(
      <RepoCard repos={[]} changes={{}} rootName="" onOpenDiff={vi.fn()} />
    );
    expect(container.textContent).toBe("");
  });
});

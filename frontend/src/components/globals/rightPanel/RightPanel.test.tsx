// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchFileContent } from "@/api/FilesApi";
import RightPanel from "./RightPanel";

vi.mock("@/api/FilesApi", () => ({
  fetchFileContent: vi.fn().mockResolvedValue({
    path: "src/a.ts",
    size: 3,
    mtime: 1,
    encoding: "utf-8",
    text: "one\n",
    truncated: false,
    sha256: "sha",
  }),
  saveFileContent: vi.fn(),
}));

afterEach(cleanup);

describe("RightPanel", () => {
  it("shows the path of the file with copy, edit and close in its header", async () => {
    const onClose = vi.fn();
    render(
      <RightPanel
        width={460}
        viewer={{ kind: "file", path: "src/a.ts" }}
        onClose={onClose}
      />
    );
    const header = screen.getByRole("banner");
    expect(header.textContent).toContain("src/a.ts");
    expect(screen.getByRole("button", { name: "Copy path" })).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Edit" })).toBeTruthy();
    expect(fetchFileContent).toHaveBeenCalledWith("src/a.ts");
    fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

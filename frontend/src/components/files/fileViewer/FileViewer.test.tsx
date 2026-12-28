// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import { fetchFileContent, saveFileContent } from "@/api/FilesApi";
import type { FileContent } from "@/globals/ts/types/ResInterfaces";
import FileViewer from "./FileViewer";
import { ReposProvider } from "@/contexts/ReposContext";

/** The side panel's header slot, where the Edit button goes. */
function slot(): HTMLElement {
  return document.body.appendChild(document.createElement("div"));
}

vi.mock("@/api/FilesApi", () => ({
  fetchFileContent: vi.fn(),
  saveFileContent: vi.fn(),
}));

const mockedFetch = vi.mocked(fetchFileContent);
const mockedSave = vi.mocked(saveFileContent);

function content(overrides: Partial<FileContent> = {}): FileContent {
  return {
    path: "notes.txt",
    size: 6,
    mtime: 1,
    encoding: "utf-8",
    text: "hello\n",
    truncated: false,
    sha256: "sha-1",
    ...overrides,
  };
}

beforeEach(() => {
  mockedFetch.mockReset().mockResolvedValue(content());
  mockedSave.mockReset();
});

afterEach(() => {
  cleanup();
});

describe("FileViewer header", () => {
  it("shows the line count and the repo branch with a dirty marker", async () => {
    mockedFetch.mockResolvedValue(
      content({ path: "demo-web/src/a.ts", text: "one\ntwo\nthree\n" })
    );
    render(
      <ReposProvider
        value={[
          {
            path: "demo-web",
            branch: "feat/x",
            default_branch: "main",
            dirty: true,
          },
        ]}
      >
        <FileViewer path="demo-web/src/a.ts" actions={slot()} />
      </ReposProvider>
    );

    expect(await screen.findByText(/3 lines/)).toBeTruthy();
    const branch = screen.getByText("feat/x");
    expect(branch.classList.contains("badge--attention")).toBe(true);
  });

  it("shows no branch for a file outside any repo", async () => {
    const { container } = render(
      <FileViewer path="notes.txt" actions={slot()} />
    );
    await screen.findByText(/1 lines/);
    expect(container.querySelector(".viewer-branch")).toBeNull();
  });
});

describe("FileViewer editing", () => {
  it("edits and saves against the loaded sha", async () => {
    mockedSave.mockResolvedValue(
      content({ text: "changed\n", sha256: "sha-2" })
    );
    render(<FileViewer path="notes.txt" actions={slot()} />);

    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const editor = screen.getByLabelText("File editor") as HTMLTextAreaElement;
    expect(editor.value).toBe("hello\n");
    expect(
      screen.getByRole("button", { name: "Save" }).hasAttribute("disabled")
    ).toBe(true);

    fireEvent.change(editor, { target: { value: "changed\n" } });
    expect(screen.getByText("Unsaved changes")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(mockedSave).toHaveBeenCalledWith("notes.txt", "changed\n", "sha-1")
    );
    expect(await screen.findByRole("button", { name: "Edit" })).toBeTruthy();
    expect(screen.getByText("changed")).toBeTruthy();
  });

  it("saves with Ctrl+S", async () => {
    mockedSave.mockResolvedValue(content({ text: "x", sha256: "sha-2" }));
    render(<FileViewer path="notes.txt" actions={slot()} />);

    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const editor = screen.getByLabelText("File editor");
    fireEvent.change(editor, { target: { value: "x" } });
    fireEvent.keyDown(editor, { key: "s", ctrlKey: true });

    await waitFor(() => expect(mockedSave).toHaveBeenCalledTimes(1));
  });

  it("offers a reload when the file changed on disk", async () => {
    mockedSave.mockRejectedValue(new ApiError(409, "file changed on disk"));
    render(<FileViewer path="notes.txt" actions={slot()} />);

    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("File editor"), {
      target: { value: "mine" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText(/file changed on disk/)).toBeTruthy();
    mockedFetch.mockResolvedValue(
      content({ text: "theirs\n", sha256: "sha-9" })
    );
    fireEvent.click(screen.getByRole("button", { name: "Reload" }));

    expect(await screen.findByText("theirs")).toBeTruthy();
    expect(screen.queryByLabelText("File editor")).toBeNull();
  });

  it("cancel drops the draft", async () => {
    render(<FileViewer path="notes.txt" actions={slot()} />);

    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("File editor"), {
      target: { value: "zzz" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.queryByLabelText("File editor")).toBeNull();
    expect(mockedSave).not.toHaveBeenCalled();
  });

  it("does not offer editing for truncated or binary files", async () => {
    mockedFetch.mockResolvedValue(content({ truncated: true }));
    const { unmount } = render(<FileViewer path="big.txt" actions={slot()} />);
    await screen.findByText(/truncated/);
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    unmount();

    mockedFetch.mockResolvedValue(
      content({ encoding: "binary", text: undefined })
    );
    render(<FileViewer path="bin.dat" actions={slot()} />);
    await screen.findByText("Binary file");
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  });
});

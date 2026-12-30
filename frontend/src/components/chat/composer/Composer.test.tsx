// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import {
  interruptSession,
  sendMessage,
  setPermissionMode,
  setSessionEffort,
} from "@/api/SessionsApi";
import {
  deleteAttachment,
  fetchDraftAttachment,
  uploadAttachment,
} from "@/services/AttachmentsService";
import type { AttachmentInfo } from "@/globals/ts/types/DataInterfaces";
import i18n, { setLanguage } from "@/libs/lang/i18n";
import { showErrorToast, showWarnToast } from "@/utils/feedback/ToastUtils";
import { pickOption, selectText } from "@/testing/select";
import Composer from "./Composer";
import { ComposerSourcesProvider } from "@/contexts/ComposerSourcesContext";
import { makeRun } from "@/testing/runs";

vi.mock("@/api/SessionsApi", () => ({
  sendMessage: vi.fn(),
  interruptSession: vi.fn(),
  setPermissionMode: vi.fn(),
  setSessionEffort: vi.fn(),
}));

vi.mock("@/utils/feedback/ToastUtils", () => ({
  showErrorToast: vi.fn(),
  showWarnToast: vi.fn(),
  showSuccessToast: vi.fn(),
}));

vi.mock("@/services/AttachmentsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/AttachmentsService")>()),
  uploadAttachment: vi.fn(),
  deleteAttachment: vi.fn(),
  fetchDraftAttachment: vi.fn(),
}));

const mockedSend = vi.mocked(sendMessage);
const mockedInterrupt = vi.mocked(interruptSession);
const mockedMode = vi.mocked(setPermissionMode);

function summary(overrides: Partial<RunSummary> = {}): RunSummary {
  return makeRun({
    run_id: "S-1",
    task: "session",
    kind: "session",
    connection: "deepseek",
    model: "deepseek-v4-flash",
    cwd: "/workspace",
    status: "idle",
    started_at: "2026-10-20T10:00:00Z",
    repo: null,
    branch: null,
    pid: null,
    ended_at: null,
    parent: null,
    effective_status: "idle",
    elapsed_s: 10,
    now: null,
    cost_usd: 0.02,
    num_turns: 3,
    permission_mode: "default",
    ...overrides,
  });
}

beforeEach(() => {
  window.localStorage.clear();
  vi.mocked(showErrorToast).mockClear();
  vi.mocked(showWarnToast).mockClear();
  vi.mocked(uploadAttachment).mockReset();
  vi.mocked(fetchDraftAttachment).mockReset();
  vi.mocked(deleteAttachment).mockReset().mockResolvedValue(undefined);
  let count = 0;
  const url = URL as unknown as {
    createObjectURL: (blob: Blob) => string;
    revokeObjectURL: (value: string) => void;
  };
  url.createObjectURL = vi.fn(() => `blob:preview-${++count}`);
  url.revokeObjectURL = vi.fn();
  mockedSend.mockReset().mockResolvedValue({ status: "accepted" });
  mockedInterrupt.mockReset().mockResolvedValue({ status: "accepted" });
  mockedMode.mockReset().mockResolvedValue({ mode: "auto" });
});

afterEach(() => {
  cleanup();
});

describe("Composer", () => {
  it("shows the short model name and keeps the full id in a tooltip", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({ model: "opencode-go/kimi-k3" })}
      />
    );

    const line = screen.getByText(/kimi-k3/);
    expect(line.textContent).not.toContain("opencode-go/");
    expect(line.getAttribute("title")).toBe("opencode-go/kimi-k3");
  });

  it("names the section of the model too, so the Go plan or the credits are clear", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({ model: "opencode-go/glm-5.4" })}
        modelSection="OpenCode Go"
      />
    );

    expect(
      screen.getByText(/GLM-5\.4 · OpenCode Go|glm-5\.4 · OpenCode Go/)
    ).toBeTruthy();
  });

  it("does not offer a model change: the model was chosen when the session started", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({ model: "claude-opus-4-8" })}
        efforts={["low", "high"]}
      />
    );

    expect(screen.getByText(/opus-4-8/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /model/i })).toBeNull();
    // The reasoning effort is the one thing this session changes from here.
    expect(screen.getByRole("button", { name: "Effort" })).toBeTruthy();
  });

  it("sends with Enter and inserts a newline with Shift+Enter", async () => {
    render(<Composer sessionId="S-1" summary={summary()} />);
    const textarea = screen.getByLabelText("Message");

    fireEvent.change(textarea, { target: { value: "hello" } });
    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: true });
    expect(mockedSend).not.toHaveBeenCalled();

    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() =>
      expect(mockedSend).toHaveBeenCalledWith("S-1", "hello")
    );
  });

  it("starts at one line and grows with the text, then goes back to one line after a send", async () => {
    render(<Composer sessionId="S-1" summary={summary()} />);
    const textarea = screen.getByLabelText("Message") as HTMLTextAreaElement;
    expect(textarea.rows).toBe(1);
    // jsdom has no layout: scrollHeight stands in for the height of the text
    let tall = 0;
    Object.defineProperty(textarea, "scrollHeight", { get: () => tall });
    tall = 96;
    fireEvent.change(textarea, { target: { value: "a\nb\nc\nd" } });
    expect(textarea.style.height).toBe("96px");
    tall = 400; // a long paste: the CSS max-height caps it and the box scrolls inside
    fireEvent.change(textarea, { target: { value: "x\n".repeat(60) } });
    expect(textarea.style.height).toBe("400px");
    tall = 24;
    fireEvent.change(textarea, { target: { value: "hello" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => expect(mockedSend).toHaveBeenCalled());
    await waitFor(() => expect(textarea.value).toBe(""));
    expect(textarea.style.height).toBe("24px");
  });

  it("keeps the effort out of the summary line and shows it as a dropdown", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({ config_options: { effort: "high" } })}
        efforts={["low", "high", "max"]}
      />
    );

    expect(screen.queryByText(/·.*high/)).toBeNull();
    expect(selectText("Effort")).toBe("High");
  });

  it("follows a new effort reported by the server, also one set from another window", () => {
    const { rerender } = render(
      <Composer
        sessionId="S-1"
        summary={summary({ config_options: { effort: "high" } })}
        efforts={["low", "high", "max"]}
      />
    );
    expect(selectText("Effort")).toBe("High");

    rerender(
      <Composer
        sessionId="S-1"
        summary={summary({ config_options: { effort: "max" } })}
        efforts={["low", "high", "max"]}
      />
    );
    expect(selectText("Effort")).toBe("Max");
  });

  it("has no effort dropdown when the model offers one level or none", () => {
    const { rerender } = render(
      <Composer sessionId="S-1" summary={summary()} efforts={["default"]} />
    );
    expect(screen.queryByRole("button", { name: "Effort" })).toBeNull();

    rerender(<Composer sessionId="S-1" summary={summary()} />);
    expect(screen.queryByRole("button", { name: "Effort" })).toBeNull();
  });

  it("changes the effort of the open session and puts it back if that fails", async () => {
    vi.mocked(setSessionEffort).mockResolvedValueOnce({ effort: "max" });
    render(
      <Composer
        sessionId="S-1"
        summary={summary({ config_options: { effort: "high" } })}
        efforts={["low", "high", "max"]}
      />
    );

    pickOption("Effort", "Max");
    await waitFor(() =>
      expect(setSessionEffort).toHaveBeenCalledWith("S-1", "max")
    );
    expect(selectText("Effort")).toBe("Max");

    vi.mocked(setSessionEffort).mockRejectedValueOnce(new Error("no option"));
    pickOption("Effort", "Low");
    await waitFor(() =>
      expect(showErrorToast).toHaveBeenCalledWith("no option")
    );
    expect(selectText("Effort")).toBe("High");
  });

  it("has no policy chip: the explanation lives in Settings", () => {
    render(<Composer sessionId="S-1" summary={summary()} />);
    expect(screen.queryByText("policy, not a sandbox")).toBeNull();
  });

  it("shows Stop instead of Send while a turn runs and interrupts it", async () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({ status: "running", effective_status: "running" })}
      />
    );

    expect(screen.queryByRole("button", { name: "Send message" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(mockedInterrupt).toHaveBeenCalledWith("S-1"));
  });

  it("changes the permission mode through the endpoint", async () => {
    render(<Composer sessionId="S-1" summary={summary()} />);

    pickOption("Permission mode", "Auto");
    await waitFor(() => expect(mockedMode).toHaveBeenCalledWith("S-1", "auto"));
  });

  it("warns (not an error) on 409 and keeps the draft", async () => {
    mockedSend.mockRejectedValueOnce(new ApiError(409, "turn in progress"));
    render(<Composer sessionId="S-1" summary={summary()} />);

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "hello" },
    });
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });

    await waitFor(() =>
      expect(showWarnToast).toHaveBeenCalledWith(
        expect.stringContaining("still running")
      )
    );
    expect(showErrorToast).not.toHaveBeenCalled();
    expect(
      (screen.getByLabelText("Message") as HTMLTextAreaElement).value
    ).toBe("hello");
  });

  it("shows a failed send as a generic error toast and keeps the draft", async () => {
    mockedSend.mockRejectedValueOnce(new ApiError(500, "boom"));
    render(<Composer sessionId="S-1" summary={summary()} />);

    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "hello" },
    });
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter" });

    // No code, so no backend text in the toast; the log has the detail.
    await waitFor(() =>
      expect(showErrorToast).toHaveBeenCalledWith(
        i18n.t("common:errors.unknown")
      )
    );
    expect(showWarnToast).not.toHaveBeenCalled();
    expect(
      (screen.getByLabelText("Message") as HTMLTextAreaElement).value
    ).toBe("hello");
  });

  it("puts the turns in the context tooltip, and no cost when unknown", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({
          context_tokens: 1000,
          context_window: 10_000,
          cost_usd: null,
        })}
      />
    );

    const tip = screen.getByRole("tooltip").textContent ?? "";
    expect(tip).toContain("3 turns");
    expect(tip).not.toContain("$");
  });

  it("explains each permission mode with a tooltip", () => {
    render(<Composer sessionId="S-1" summary={summary()} />);

    fireEvent.click(screen.getByLabelText("Permission mode"));
    const panel = screen.getByRole("listbox", { name: "Permission mode" });
    const titles = within(panel)
      .getAllByRole("option")
      .map((option) => option.getAttribute("title"));
    expect(titles).toEqual([
      "Ask before edits and commands (some agents run read-only commands without asking)",
      "Auto-approve file edits; other commands still ask",
      "Never asks: every action runs with your own permissions, even outside the project.",
    ]);
  });

  it("uses the reviewed hint for Auto when the session runs under the reviewer", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({ auto_review: true })}
        permissionModes={["default", "acceptEdits", "auto"]}
      />
    );

    fireEvent.click(screen.getByLabelText("Permission mode"));
    const panel = screen.getByRole("listbox", { name: "Permission mode" });
    expect(
      within(panel).getByRole("option", { name: "Auto" }).getAttribute("title")
    ).toBe(
      "The agent reviews risky actions by itself and asks you only when it is stopped. Reviews may use some of your plan."
    );
  });

  it("offers Auto in a Trusted project and drops it in a Restricted one", () => {
    const { unmount } = render(
      <Composer
        sessionId="S-1"
        summary={summary()}
        permissionModes={["default", "acceptEdits", "auto"]}
      />
    );
    fireEvent.click(screen.getByLabelText("Permission mode"));
    let panel = screen.getByRole("listbox", { name: "Permission mode" });
    expect(within(panel).getByRole("option", { name: "Auto" })).toBeTruthy();
    unmount();

    render(
      <Composer
        sessionId="S-1"
        summary={summary()}
        permissionModes={["default", "acceptEdits", "auto"]}
        trusted={false}
      />
    );
    fireEvent.click(screen.getByLabelText("Permission mode"));
    panel = screen.getByRole("listbox", { name: "Permission mode" });
    expect(within(panel).queryByRole("option", { name: "Auto" })).toBeNull();
    expect(within(panel).getAllByRole("option")).toHaveLength(2);
  });

  it("lists only the permission modes the agent really has", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary()}
        permissionModes={["default", "acceptEdits"]}
      />
    );

    fireEvent.click(screen.getByLabelText("Permission mode"));
    const panel = screen.getByRole("listbox", { name: "Permission mode" });
    expect(within(panel).getAllByRole("option")).toHaveLength(2);
    expect(
      within(panel).getByRole("option", { name: "Accept edits" })
    ).toBeTruthy();
    expect(within(panel).queryByRole("option", { name: "Plan" })).toBeNull();
    expect(within(panel).queryByRole("option", { name: "Auto" })).toBeNull();
  });

  it("keeps the kind label's own capital in the composer line", async () => {
    await setLanguage("it");
    render(
      <Composer
        sessionId="S-1"
        summary={summary({ session_kind: "reasoning" })}
      />
    );

    expect(await screen.findByText(/Lead/)).toBeTruthy();
    expect(screen.queryByText(/ragionamento/)).toBeNull();
    await setLanguage("en");
  });

  it("shows no permission selector when the agent has only one mode", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary()}
        permissionModes={["default"]}
      />
    );

    expect(screen.queryByLabelText("Permission mode")).toBeNull();
  });

  it("still lists a saved mode the agent no longer offers", () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({ permission_mode: "acceptEdits" })}
        permissionModes={["default", "auto"]}
      />
    );

    fireEvent.click(screen.getByLabelText("Permission mode"));
    const panel = screen.getByRole("listbox", { name: "Permission mode" });
    expect(within(panel).getAllByRole("option")).toHaveLength(3);
    expect(
      within(panel).getByRole("option", { name: "Accept edits" })
    ).toBeTruthy();
  });
});

describe("Composer suggestions", () => {
  it("offers the agent's own commands with a hint, a description and its source", async () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({
          available_commands: [
            {
              name: "review",
              description: "Review the changes",
              hint: "<path>",
            },
            { name: "compact", description: "Compact the conversation" },
          ],
        })}
        agentSource="Claude Code"
      />
    );
    const textarea = screen.getByLabelText("Message") as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "/", selectionStart: 1 } });

    const option = await screen.findByRole("option", { name: /review/ });
    expect(option.textContent).toContain("<path>");
    expect(option.textContent).toContain("Review the changes");
    expect(option.textContent).toContain("Claude Code");
    expect(
      screen.getByRole("option", { name: /compact/ }).textContent
    ).toContain("Compact the conversation");
  });

  it("filters by prefix first, then by a substring of the name or description", async () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({
          available_commands: [
            { name: "compact", description: "Compact the conversation" },
            { name: "review", description: "Review the changes" },
          ],
        })}
      />
    );
    const textarea = screen.getByLabelText("Message") as HTMLTextAreaElement;

    fireEvent.change(textarea, {
      target: { value: "/rev", selectionStart: 4 },
    });
    await screen.findByRole("option", { name: /review/ });
    expect(screen.queryByRole("option", { name: /compact/ })).toBeNull();

    // "conversation" is only in compact's description: a substring match still finds it.
    fireEvent.change(textarea, {
      target: { value: "/convers", selectionStart: 8 },
    });
    await screen.findByRole("option", { name: /compact/ });
    expect(screen.queryByRole("option", { name: /review/ })).toBeNull();
  });

  it("puts a chosen command with its name and a space, ready for its arguments", async () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({
          available_commands: [
            {
              name: "review",
              description: "Review the changes",
              hint: "<path>",
            },
          ],
        })}
      />
    );
    const textarea = screen.getByLabelText("Message") as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "/re", selectionStart: 3 } });
    fireEvent.mouseDown(await screen.findByRole("option", { name: /review/ }));

    expect(textarea.value).toBe("/review ");
    expect(textarea.selectionStart).toBe("/review ".length);
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("says the agent advertised no commands when only / is typed", async () => {
    render(<Composer sessionId="S-1" summary={summary()} />);
    const textarea = screen.getByLabelText("Message") as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "/", selectionStart: 1 } });

    const list = await screen.findByRole("listbox");
    expect(list.textContent).toMatch(
      /No commands from the agent|Nessun comando dall’agente/
    );
  });

  it("selects with the keyboard and does not send on Enter while the list is open", async () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({
          available_commands: [
            { name: "a-one", description: "The first command" },
            { name: "a-two", description: "The second command" },
          ],
        })}
      />
    );
    const textarea = screen.getByLabelText("Message") as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "/a", selectionStart: 2 } });
    await screen.findByRole("listbox");
    fireEvent.keyDown(textarea, { key: "ArrowDown" });
    fireEvent.keyDown(textarea, { key: "Enter" });

    expect(textarea.value).toBe("/a-two ");
    expect(mockedSend).not.toHaveBeenCalled();
  });

  it("closes the list with Escape", async () => {
    render(
      <Composer
        sessionId="S-1"
        summary={summary({
          available_commands: [
            { name: "a-one", description: "The first command" },
            { name: "a-two", description: "The second command" },
          ],
        })}
      />
    );
    const textarea = screen.getByLabelText("Message");

    fireEvent.change(textarea, { target: { value: "/a", selectionStart: 2 } });
    await screen.findByRole("listbox");
    fireEvent.keyDown(textarea, { key: "Escape" });

    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("suggests project files after @ and loads them on demand", () => {
    const loadFiles = vi.fn();
    render(
      <ComposerSourcesProvider
        value={{ filePaths: ["src/app.py", "docs/readme.md"], loadFiles }}
      >
        <Composer sessionId="S-1" summary={summary()} />
      </ComposerSourcesProvider>
    );
    const textarea = screen.getByLabelText("Message") as HTMLTextAreaElement;

    fireEvent.change(textarea, {
      target: { value: "look at @app", selectionStart: 12 },
    });
    expect(loadFiles).toHaveBeenCalled();
    fireEvent.mouseDown(screen.getByRole("option", { name: /src\/app\.py/ }));

    expect(textarea.value).toBe("look at @src/app.py ");
  });

  function info(overrides: Partial<AttachmentInfo> = {}): AttachmentInfo {
    return {
      id: "att-0123456789abcdef",
      name: "brief.pdf",
      size: 10,
      mime: "application/pdf",
      ...overrides,
    };
  }

  it("keeps Send disabled while files upload, sends their ids with no text, then clears them", async () => {
    let resolveUpload!: (value: AttachmentInfo) => void;
    vi.mocked(uploadAttachment).mockReturnValue(
      new Promise<AttachmentInfo>((resolve) => {
        resolveUpload = resolve;
      })
    );
    render(<Composer sessionId="S-1" summary={summary()} />);
    const file = new File(["%PDF"], "brief.pdf", { type: "application/pdf" });

    fireEvent.change(
      document.querySelector('input[type="file"]') as HTMLInputElement,
      { target: { files: [file] } }
    );
    await waitFor(() => expect(screen.getByText("brief.pdf")).toBeTruthy());
    const send = screen.getByRole("button", {
      name: "Send message",
    }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);

    resolveUpload(info());
    await waitFor(() => expect(send.disabled).toBe(false));

    fireEvent.click(send);
    await waitFor(() =>
      expect(mockedSend).toHaveBeenCalledWith("S-1", "", [
        "att-0123456789abcdef",
      ])
    );
    await waitFor(() => expect(screen.queryByText("brief.pdf")).toBeNull());
    expect(
      Object.keys(window.localStorage).filter((key) =>
        key.startsWith("chassis.attachments.")
      )
    ).toEqual([]);
  });

  it("shows a failed upload, retries it and re-enables Send", async () => {
    vi.mocked(uploadAttachment)
      .mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValueOnce(info());
    render(<Composer sessionId="S-1" summary={summary()} />);
    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "look" },
    });
    fireEvent.change(
      document.querySelector('input[type="file"]') as HTMLInputElement,
      {
        target: {
          files: [new File(["%PDF"], "brief.pdf", { type: "application/pdf" })],
        },
      }
    );

    await waitFor(() => expect(screen.getByText("Upload failed")).toBeTruthy());
    expect(
      (
        screen.getByRole("button", {
          name: "Send message",
        }) as HTMLButtonElement
      ).disabled
    ).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    await waitFor(() => expect(screen.getByText("10 B")).toBeTruthy());
    expect(
      (
        screen.getByRole("button", {
          name: "Send message",
        }) as HTMLButtonElement
      ).disabled
    ).toBe(false);
  });

  it("removes a ready attachment and deletes its draft", async () => {
    vi.mocked(uploadAttachment).mockResolvedValue(info());
    render(<Composer sessionId="S-1" summary={summary()} />);
    fireEvent.change(
      document.querySelector('input[type="file"]') as HTMLInputElement,
      {
        target: {
          files: [new File(["%PDF"], "brief.pdf", { type: "application/pdf" })],
        },
      }
    );
    await waitFor(() => expect(screen.getByText("brief.pdf")).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "Remove brief.pdf" }));

    await waitFor(() => expect(screen.queryByText("brief.pdf")).toBeNull());
    expect(deleteAttachment).toHaveBeenCalledWith("att-0123456789abcdef");
  });

  it("restores a draft attachment with its thumbnail from the server", async () => {
    window.localStorage.setItem(
      "chassis.attachments.S-1",
      JSON.stringify([
        {
          id: "att-0123456789abcdef",
          name: "pixel.png",
          size: 4,
          mime: "image/png",
        },
      ])
    );
    vi.mocked(fetchDraftAttachment).mockResolvedValue({
      state: "ok",
      blob: new Blob(["png"], { type: "image/png" }),
    });
    const { container } = render(
      <Composer sessionId="S-1" summary={summary()} />
    );

    await waitFor(() => expect(screen.getByText("pixel.png")).toBeTruthy());
    expect(fetchDraftAttachment).toHaveBeenCalledWith(
      "att-0123456789abcdef",
      true
    );
    expect(
      container.querySelector(".att-card img")?.getAttribute("src")
    ).toMatch(/^blob:/);
    expect(
      (
        screen.getByRole("button", {
          name: "Send message",
        }) as HTMLButtonElement
      ).disabled
    ).toBe(false);
  });
});

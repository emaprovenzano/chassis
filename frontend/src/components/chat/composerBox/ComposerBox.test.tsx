// @vitest-environment jsdom
import { createRef } from "react";
import {
  cleanup,
  createEvent,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { useComposerSuggestions } from "@/hooks/useComposerSuggestions";
import type { AttachmentsController } from "@/hooks/useAttachments";
import { showWarnToast } from "@/utils/feedback/ToastUtils";
import ComposerBox from "./ComposerBox";

vi.mock("@/utils/feedback/ToastUtils", () => ({
  showWarnToast: vi.fn(),
  showErrorToast: vi.fn(),
  showSuccessToast: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.mocked(showWarnToast).mockClear();
});

function controller(
  overrides: Partial<AttachmentsController> = {}
): AttachmentsController {
  return {
    items: [],
    uploading: false,
    failed: false,
    add: vi.fn(),
    remove: vi.fn(),
    retry: vi.fn(),
    clear: vi.fn(),
    ...overrides,
  };
}

function suggestions(
  count: number,
  activeIndex: number
): ReturnType<typeof useComposerSuggestions> {
  return {
    suggestions: Array.from({ length: count }, (_, index) => ({
      key: `command:c${index}`,
      label: `/c${index}`,
      hint: "",
      description: "",
      source: "Claude Code",
      replacement: `/c${index} `,
    })),
    popupOpen: true,
    emptyNotice: false,
    activeIndex,
    setActiveIndex: () => undefined,
    setCaret: () => undefined,
    choose: () => undefined,
    handleKeyDown: () => false,
  };
}

describe("ComposerBox suggestions", () => {
  it("lists every command and keeps the highlighted row in view", () => {
    const scrollIntoView = vi.fn();
    Object.defineProperty(Element.prototype, "scrollIntoView", {
      value: scrollIntoView,
      configurable: true,
    });

    render(
      <ComposerBox
        draft="/"
        onDraft={() => undefined}
        sug={suggestions(20, 19)}
        textareaRef={createRef<HTMLTextAreaElement>()}
        attachments={controller()}
        placeholder="Message"
        rows={1}
        onKeyDown={() => undefined}
        send={{
          canSend: true,
          onSend: () => undefined,
          label: "Send",
          title: "Send",
        }}
      />
    );

    const rows = screen.getAllByRole("option");
    expect(rows).toHaveLength(20);
    expect(scrollIntoView).toHaveBeenCalledTimes(1);
    // The last row (ArrowDown wraps to it) is the one the list scrolls to.
    expect(scrollIntoView.mock.instances[0]).toBe(rows[19]);
  });
});

describe("ComposerBox attachments", () => {
  function renderBox(attachments: AttachmentsController, canSend = true) {
    render(
      <ComposerBox
        draft=""
        onDraft={() => undefined}
        sug={suggestions(0, 0)}
        textareaRef={createRef<HTMLTextAreaElement>()}
        attachments={attachments}
        placeholder="Message"
        rows={1}
        onKeyDown={() => undefined}
        send={{
          canSend,
          onSend: () => undefined,
          label: "Send",
          title: "Send",
        }}
      />
    );
    return attachments;
  }

  function dataTransfer(
    files: File[],
    options: {
      types?: string[];
      items?: unknown[];
    } = {}
  ): DataTransfer {
    return {
      types: options.types ?? ["Files"],
      files,
      items: options.items ?? [],
    } as unknown as DataTransfer;
  }

  it("pastes an image from the clipboard", () => {
    const attachments = renderBox(controller());
    const image = new File(["png"], "clip.png", { type: "image/png" });
    const textarea = screen.getByLabelText("Message");

    fireEvent.paste(textarea, {
      clipboardData: {
        files: [image],
        getData: () => "",
      },
    });

    expect(attachments.add).toHaveBeenCalledWith([image]);
  });

  it("lets the copied text win when the clipboard has text and a file", () => {
    const attachments = renderBox(controller());
    const image = new File(["png"], "clip.png", { type: "image/png" });
    const textarea = screen.getByLabelText("Message");

    fireEvent.paste(textarea, {
      clipboardData: {
        files: [image],
        getData: () => "copied text",
      },
    });

    expect(attachments.add).not.toHaveBeenCalled();
  });

  it("drops files on the box with an accent border and the drop notice", async () => {
    const attachments = renderBox(controller());
    const box = document.querySelector(".comp-in") as HTMLElement;
    const file = new File(["a"], "a.txt", { type: "text/plain" });
    const transfer = dataTransfer([file]);

    fireEvent.dragOver(box, { dataTransfer: transfer });
    expect(box.classList.contains("is-dropping")).toBe(true);
    expect(screen.getByText("Drop files here")).toBeTruthy();

    fireEvent.drop(box, { dataTransfer: transfer });

    await waitFor(() => expect(attachments.add).toHaveBeenCalledWith([file]));
    expect(box.classList.contains("is-dropping")).toBe(false);
  });

  it("lets dragged text drop into the box: no preventDefault and no drop notice", () => {
    const attachments = renderBox(controller());
    const box = document.querySelector(".comp-in") as HTMLElement;
    const transfer = {
      types: ["text/plain"],
      files: [],
      items: [{ kind: "string", type: "text/plain" }],
    } as unknown as DataTransfer;

    const over = createEvent.dragOver(box, { dataTransfer: transfer });
    fireEvent(box, over);

    expect(over.defaultPrevented).toBe(false);
    expect(screen.queryByText("Drop files here")).toBeNull();
    expect(box.classList.contains("is-dropping")).toBe(false);

    const drop = createEvent.drop(box, { dataTransfer: transfer });
    fireEvent(box, drop);
    expect(drop.defaultPrevented).toBe(false);
    expect(attachments.add).not.toHaveBeenCalled();
  });

  it("shows a toast for a dropped folder and adds nothing", async () => {
    const attachments = renderBox(controller());
    const box = document.querySelector(".comp-in") as HTMLElement;
    const transfer = dataTransfer([], {
      items: [
        {
          webkitGetAsEntry: () => ({ isDirectory: true, isFile: false }),
        },
      ],
    });

    fireEvent.drop(box, { dataTransfer: transfer });

    await waitFor(() =>
      expect(showWarnToast).toHaveBeenCalledWith(
        "Folders cannot be attached: tag them with @ or write the path"
      )
    );
    expect(attachments.add).not.toHaveBeenCalled();
  });

  it("disables Send while an upload runs or has failed", () => {
    const { rerender } = render(
      <ComposerBox
        draft="hello"
        onDraft={() => undefined}
        sug={suggestions(0, 0)}
        textareaRef={createRef<HTMLTextAreaElement>()}
        attachments={controller({ uploading: true })}
        placeholder="Message"
        rows={1}
        onKeyDown={() => undefined}
        send={{
          canSend: true,
          onSend: () => undefined,
          label: "Send",
          title: "Send",
        }}
      />
    );
    expect(
      (screen.getByRole("button", { name: "Send" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);

    rerender(
      <ComposerBox
        draft="hello"
        onDraft={() => undefined}
        sug={suggestions(0, 0)}
        textareaRef={createRef<HTMLTextAreaElement>()}
        attachments={controller({ failed: true })}
        placeholder="Message"
        rows={1}
        onKeyDown={() => undefined}
        send={{
          canSend: true,
          onSend: () => undefined,
          label: "Send",
          title: "Send",
        }}
      />
    );
    expect(
      (screen.getByRole("button", { name: "Send" }) as HTMLButtonElement)
        .disabled
    ).toBe(true);
  });

  it("opens the hidden file input from the attach button and adds the picked files", () => {
    const attachments = renderBox(controller());
    const input = document.querySelector(
      'input[type="file"]'
    ) as HTMLInputElement;
    expect(input.multiple).toBe(true);
    const click = vi.spyOn(input, "click").mockImplementation(() => undefined);
    fireEvent.click(screen.getByRole("button", { name: "Attach files" }));
    expect(click).toHaveBeenCalled();

    const file = new File(["a"], "picked.txt", { type: "text/plain" });
    fireEvent.change(input, { target: { files: [file] } });
    expect(attachments.add).toHaveBeenCalledWith([file]);
  });
});

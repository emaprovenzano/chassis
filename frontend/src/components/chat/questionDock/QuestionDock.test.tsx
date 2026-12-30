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
import type { Question } from "@/globals/ts/types/ResInterfaces";
import { sendMessage } from "@/services/SessionsService";
import { OpRes } from "@/utils/enums/ActionOps";
import QuestionDock from "./QuestionDock";

vi.mock("@/services/SessionsService", () => ({
  sendMessage: vi.fn(),
}));

const mockedSend = vi.mocked(sendMessage);

function option(label: string, description: string | null = null) {
  return { label, description };
}

function singleQuestion(overrides: Partial<Question> = {}): Question {
  return {
    id: "q-1",
    asked_at: "2026-12-30T10:00:00Z",
    questions: [
      {
        question: "Which colour should I use?",
        header: "Colour",
        options: [
          option("Blue", "Calm and familiar"),
          option("Amber", "Warm and bright"),
        ],
        multiple: false,
      },
    ],
    ...overrides,
  };
}

function twoQuestions(): Question {
  return {
    id: "q-2",
    asked_at: "2026-12-30T10:00:00Z",
    questions: [
      {
        question: "Pick colours",
        header: "Colours",
        options: [option("Red"), option("Green")],
        multiple: true,
      },
      {
        question: "Which size?",
        header: "Size",
        options: [option("Small"), option("Large")],
        multiple: false,
      },
    ],
  };
}

function visiblePanel(): HTMLElement {
  const panel = document.querySelector<HTMLElement>(
    ".question-dock__panel:not([hidden])"
  );
  if (!panel) {
    throw new Error("no visible question panel");
  }
  return panel;
}

function sendButton(): HTMLButtonElement {
  return screen.getByRole("button", {
    name: "Send answer",
  }) as HTMLButtonElement;
}

beforeEach(() => {
  mockedSend.mockReset().mockResolvedValue(OpRes.success);
});

afterEach(() => {
  cleanup();
});

describe("QuestionDock", () => {
  it("shows one question with no tabs and sends the chosen option", async () => {
    render(
      <QuestionDock sessionId="S-1" question={singleQuestion()} busy={false} />
    );

    const region = screen.getByRole("region", {
      name: "The agent has a question",
    });
    expect(within(region).queryAllByRole("tab")).toHaveLength(0);
    expect(within(region).getByRole("group")).toBeTruthy();
    expect(within(region).getByText("Which colour should I use?")).toBeTruthy();
    expect(within(region).getByText("Calm and familiar")).toBeTruthy();
    expect(sendButton().disabled).toBe(true);

    const radios = within(region).getAllByRole("radio");
    expect(radios).toHaveLength(3);
    expect(
      radios.every((input) => (input as HTMLInputElement).type === "radio")
    ).toBe(true);
    fireEvent.click(radios[0]);
    expect(sendButton().disabled).toBe(false);
    // Choosing an option never sends by itself.
    expect(mockedSend).not.toHaveBeenCalled();

    fireEvent.click(sendButton());
    await waitFor(() =>
      expect(mockedSend).toHaveBeenCalledWith(
        "S-1",
        "Which colour should I use?\nBlue"
      )
    );
    await waitFor(() => expect(screen.queryByRole("region")).toBeNull());
  });

  it("shows several questions as tabs, single and multiple, with Other alone and with options", async () => {
    render(
      <QuestionDock sessionId="S-1" question={twoQuestions()} busy={false} />
    );

    expect(screen.getByText("The agent has 2 questions")).toBeTruthy();
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.textContent?.trim())).toEqual([
      "Colours",
      "Size",
    ]);
    expect(sendButton().disabled).toBe(true);

    const first = visiblePanel();
    const checks = within(first).getAllByRole("checkbox");
    expect(checks).toHaveLength(3);
    fireEvent.click(checks[0]);
    fireEvent.click(checks[1]);
    fireEvent.change(within(first).getByLabelText("Answer in your own words"), {
      target: { value: "Custom" },
    });
    expect(
      (
        within(first).getByLabelText(
          "Answer in your own words"
        ) as HTMLInputElement
      ).value
    ).toBe("Custom");
    await waitFor(() =>
      expect(
        screen.getAllByRole("tab")[0].querySelector(".question-dock__check")
      ).not.toBeNull()
    );
    expect(
      screen.getAllByRole("tab")[1].querySelector(".question-dock__check")
    ).toBeNull();

    fireEvent.click(tabs[1]);
    const second = visiblePanel();
    const radios = within(second).getAllByRole("radio");
    expect(radios).toHaveLength(3);
    fireEvent.change(
      within(second).getByLabelText("Answer in your own words"),
      {
        target: { value: "XL" },
      }
    );
    expect((radios[2] as HTMLInputElement).checked).toBe(true);
    expect(sendButton().disabled).toBe(false);

    fireEvent.click(sendButton());
    await waitFor(() =>
      expect(mockedSend).toHaveBeenCalledWith(
        "S-1",
        "Pick colours\nRed, Green, Custom\n\nWhich size?\nXL"
      )
    );
  });

  it("keeps the answer disabled while a turn runs", () => {
    const { rerender } = render(
      <QuestionDock sessionId="S-1" question={singleQuestion()} busy={true} />
    );
    const blue = within(visiblePanel()).getAllByRole("radio")[0];
    fireEvent.click(blue);
    expect(sendButton().disabled).toBe(true);

    rerender(
      <QuestionDock sessionId="S-1" question={singleQuestion()} busy={false} />
    );
    expect(sendButton().disabled).toBe(false);
  });

  it("starts closed with its notice when a draft is waiting", () => {
    render(
      <QuestionDock
        sessionId="S-1"
        question={singleQuestion()}
        busy={false}
        hasDrafts={true}
      />
    );
    expect(screen.queryByRole("region")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Question waiting" })
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send answer" })).toBeNull();
  });

  it("opens from the notice while a draft is still waiting", () => {
    render(
      <QuestionDock
        sessionId="S-1"
        question={singleQuestion()}
        busy={false}
        hasDrafts={true}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Question waiting" }));
    expect(
      screen.getByRole("region", { name: "The agent has a question" })
    ).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Question waiting" })
    ).toBeNull();
  });

  it("opens by itself when the last draft leaves", () => {
    const { rerender } = render(
      <QuestionDock
        sessionId="S-1"
        question={singleQuestion()}
        busy={false}
        hasDrafts={true}
      />
    );
    expect(screen.queryByRole("region")).toBeNull();
    rerender(
      <QuestionDock
        sessionId="S-1"
        question={singleQuestion()}
        busy={false}
        hasDrafts={false}
      />
    );
    expect(
      screen.getByRole("region", { name: "The agent has a question" })
    ).toBeTruthy();
  });

  it("stays closed when the user closed it, even when drafts leave", () => {
    const close = () =>
      screen.getByRole("button", { name: "Close" }) as HTMLButtonElement;
    const { rerender } = render(
      <QuestionDock
        sessionId="S-1"
        question={singleQuestion()}
        busy={false}
        hasDrafts={false}
      />
    );
    fireEvent.click(close());
    rerender(
      <QuestionDock
        sessionId="S-1"
        question={singleQuestion()}
        busy={false}
        hasDrafts={true}
      />
    );
    expect(screen.queryByRole("region")).toBeNull();
    rerender(
      <QuestionDock
        sessionId="S-1"
        question={singleQuestion()}
        busy={false}
        hasDrafts={false}
      />
    );
    expect(screen.queryByRole("region")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Question waiting" })
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Question waiting" }));
    expect(
      screen.getByRole("region", { name: "The agent has a question" })
    ).toBeTruthy();
  });

  it("closes without answering and opens again from the badge", () => {
    render(
      <QuestionDock sessionId="S-1" question={singleQuestion()} busy={false} />
    );
    const blue = within(visiblePanel()).getAllByRole("radio")[0];
    fireEvent.click(blue);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));

    expect(screen.queryByRole("region")).toBeNull();
    expect(mockedSend).not.toHaveBeenCalled();
    const badge = screen.getByRole("button", { name: "Question waiting" });
    fireEvent.click(badge);
    expect(
      screen.getByRole("region", { name: "The agent has a question" })
    ).toBeTruthy();
    expect(
      (within(visiblePanel()).getAllByRole("radio")[0] as HTMLInputElement)
        .checked
    ).toBe(true);
    expect(sendButton().disabled).toBe(false);
  });

  it("keeps the box and the choices when the send fails", async () => {
    mockedSend.mockResolvedValue(OpRes.fail);
    render(
      <QuestionDock sessionId="S-1" question={twoQuestions()} busy={false} />
    );

    const first = visiblePanel();
    fireEvent.click(within(first).getAllByRole("checkbox")[0]);
    fireEvent.change(within(first).getByLabelText("Answer in your own words"), {
      target: { value: "keep me" },
    });
    fireEvent.click(screen.getAllByRole("tab")[1]);
    const second = visiblePanel();
    fireEvent.click(within(second).getAllByRole("radio")[1]);

    fireEvent.click(sendButton());
    await waitFor(() => expect(mockedSend).toHaveBeenCalledTimes(1));
    expect(screen.getByRole("region")).toBeTruthy();

    fireEvent.click(screen.getAllByRole("tab")[0]);
    expect(
      (within(visiblePanel()).getAllByRole("checkbox")[0] as HTMLInputElement)
        .checked
    ).toBe(true);
    expect(
      (
        within(visiblePanel()).getByLabelText(
          "Answer in your own words"
        ) as HTMLInputElement
      ).value
    ).toBe("keep me");
    fireEvent.click(screen.getAllByRole("tab")[1]);
    expect(
      (within(visiblePanel()).getAllByRole("radio")[1] as HTMLInputElement)
        .checked
    ).toBe(true);
  });

  it("shows HTML in a label as plain text", () => {
    const malicious = "<b>Bold</b> & <i>unsafe</i>";
    const question: Question = {
      id: "q-html",
      asked_at: "2026-12-30T10:00:00Z",
      questions: [
        {
          question: "<script>alert(1)</script> question",
          header: "Html",
          options: [option(malicious), option("Plain")],
          multiple: false,
        },
      ],
    };
    const { container } = render(
      <QuestionDock sessionId="S-1" question={question} busy={false} />
    );
    expect(screen.getByText(malicious)).toBeTruthy();
    expect(screen.getByText("<script>alert(1)</script> question")).toBeTruthy();
    expect(
      container.querySelector(".question-dock__option-label b")
    ).toBeNull();
    expect(
      container.querySelector(".question-dock__option-label i")
    ).toBeNull();
    expect(container.querySelector("script")).toBeNull();
  });

  it("takes no focus when it appears and sends from the keyboard with Enter", async () => {
    const outside = document.createElement("button");
    document.body.appendChild(outside);
    outside.focus();
    render(
      <QuestionDock sessionId="S-1" question={singleQuestion()} busy={false} />
    );
    expect(document.activeElement).toBe(outside);
    outside.remove();

    const other = within(visiblePanel()).getByLabelText(
      "Answer in your own words"
    );
    fireEvent.keyDown(other, { key: "Enter" });
    expect(mockedSend).not.toHaveBeenCalled();

    fireEvent.change(other, { target: { value: "teal" } });
    expect(
      (within(visiblePanel()).getAllByRole("radio")[2] as HTMLInputElement)
        .checked
    ).toBe(true);
    fireEvent.keyDown(other, { key: "Enter" });
    await waitFor(() =>
      expect(mockedSend).toHaveBeenCalledWith(
        "S-1",
        "Which colour should I use?\nteal"
      )
    );
  });
});

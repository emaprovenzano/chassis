// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import i18n from "@/libs/lang/i18n";
import type {
  NoticeUpdate,
  UserMessageChunk,
} from "@/globals/ts/types/DataInterfaces";
import { makeEvent, textEvent } from "@/testing/events";
import { buildTimeline } from "@/utils/TimelineUtils";
import EventNode from "./EventNode";

afterEach(cleanup);

describe("EventNode", () => {
  it("renders chunks that split a bold word as one bold word in one paragraph", () => {
    const [node] = buildTimeline(
      [textEvent(0, "Ciao! Il task **Go-"), textEvent(1, "live** è in corso")],
      { joinChunks: true }
    );
    if (node.type !== "event") {
      throw new Error("expected an event node");
    }

    const { container } = render(
      <EventNode
        node={node}
        previous={undefined}
        next={undefined}
        summary={{ connection: "opencode", model: "x" } as RunSummary}
        header
      />
    );

    expect(container.querySelectorAll(".msg-a")).toHaveLength(1);
    expect(container.querySelectorAll("p")).toHaveLength(1);
    expect(container.querySelector("strong")?.textContent).toBe("Go-live");
  });

  function notice(update: Partial<NoticeUpdate>) {
    const [node] = buildTimeline([
      makeEvent(0, {
        sessionUpdate: "notice",
        severity: "warning",
        title: "write denied",
        ...update,
      }),
    ]);
    if (node.type !== "event") {
      throw new Error("expected an event node");
    }
    return render(
      <EventNode
        node={node}
        previous={undefined}
        next={undefined}
        summary={{} as RunSummary}
        header={false}
      />
    );
  }

  it("shows a notice of a known code translated, the raw text behind Details", () => {
    i18n.addResourceBundle("en", "chat", {
      notice: {
        demo: { title: "Blocked {{path}}", body: "Because of {{roots}}." },
      },
    });
    const { container } = notice({
      code: "demo",
      path: "CLAUDE.md",
      roots: [".chassis", "~/.claude"],
      description: "raw english reason",
    });

    expect(container.querySelector(".banner--card.banner--warn")).toBeTruthy();
    expect(screen.getByText("Blocked CLAUDE.md")).toBeTruthy();
    expect(
      screen.getByText(/Because of .chassis and ~\/\.claude\./)
    ).toBeTruthy();
    expect(screen.getByText("Details")).toBeTruthy();
    expect(screen.getByText("raw english reason")).toBeTruthy();
    // The details are a Disclosure, whose summary has the class the focus rule needs
    const summary = container.querySelector(
      ".event-notice__details .disclosure__summary"
    );
    expect(summary?.textContent).toBe("Details");
    expect(
      container.querySelector(".event-notice__details .disclosure__body pre")
        ?.textContent
    ).toBe("raw english reason");
  });

  it("shows a notice of an unknown code as it is, with no Details", () => {
    const { container } = notice({
      severity: "error",
      code: "nothing_like_it",
      title: "effort not applied",
      description: "the model has no such level",
    });

    expect(container.querySelector(".banner--danger")).toBeTruthy();
    expect(screen.getByText("effort not applied")).toBeTruthy();
    expect(screen.getByText("the model has no such level")).toBeTruthy();
    expect(screen.queryByText("Details")).toBeNull();
  });

  it("renders a user message that has only files", () => {
    const update: UserMessageChunk = {
      sessionUpdate: "user_message_chunk",
      content: { type: "text", text: "" },
      attachments: [
        {
          id: "att-0123456789abcdef",
          name: "pixel.png",
          size: 4,
          mime: "image/png",
        },
      ],
    };
    const [node] = buildTimeline([makeEvent(1, update)]);
    if (node.type !== "event") {
      throw new Error("expected an event node");
    }

    const { container } = render(
      <EventNode
        node={node}
        previous={undefined}
        next={undefined}
        summary={
          { run_id: "S-1", connection: "opencode", model: "x" } as RunSummary
        }
        header={false}
      />
    );

    expect(container.querySelector(".msg-u")).toBeTruthy();
    expect(screen.getByText("pixel.png")).toBeTruthy();
  });
});

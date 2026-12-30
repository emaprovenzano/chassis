// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import Thread from "@/components/chat/thread/Thread";
import StartingSession from "./StartingSession";

afterEach(cleanup);

describe("StartingSession", () => {
  it("shows the message in the chat's own column and bubble, then the stages", () => {
    const { container } = render(
      <Thread className="chat-thread">
        <StartingSession
          text="count the files"
          agent="Claude Pro"
          stage="agent"
        />
      </Thread>
    );

    const bubble = container.querySelector(".thread.chat-thread .msg-u");
    expect(bubble?.textContent).toContain("count the files");
    expect(bubble?.querySelector(".who")?.textContent).toBe("You");
    expect(container.querySelector(".starting-session__msg")).toBeNull();
    expect(container.querySelector(".starting-session__who")).toBeNull();
  });

  it("shows the message and the three stages in order, then the last one while waiting", () => {
    const { rerender } = render(
      <StartingSession
        text="count the files"
        agent="Claude Pro"
        stage="agent"
      />
    );

    expect(screen.getByText("count the files")).toBeTruthy();
    const lines = () =>
      screen.getAllByRole("listitem").map((line) => line.textContent);
    expect(lines()).toEqual([
      "Starting Claude Pro…",
      "Opening the session…",
      "Waiting for the answer…",
    ]);
    expect(
      screen.getAllByRole("listitem").map((line) => line.className)
    ).toEqual([
      "start-stages__line is-active",
      "start-stages__line is-pending",
      "start-stages__line is-pending",
    ]);

    rerender(
      <StartingSession
        text="count the files"
        agent="Claude Pro"
        stage="waiting"
      />
    );
    expect(
      screen.getAllByRole("listitem").map((line) => line.className)
    ).toEqual([
      "start-stages__line is-done",
      "start-stages__line is-done",
      "start-stages__line is-active",
    ]);
  });

  it("shows the files of the first message as cards under the text", () => {
    render(
      <StartingSession
        text="look"
        attachments={[
          {
            id: "att-0123456789abcdef",
            name: "pixel.png",
            size: 4,
            mime: "image/png",
          },
        ]}
        agent="Claude Pro"
        stage="agent"
      />
    );

    expect(screen.getByText("pixel.png")).toBeTruthy();
    expect(document.querySelectorAll(".att-card")).toHaveLength(1);
  });
});

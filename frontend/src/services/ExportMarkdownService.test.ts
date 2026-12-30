import { describe, expect, it } from "vitest";
import { makeEvent, textEvent, toolCallEvent } from "@/testing/events";
import {
  buildExport,
  conversationTurns,
  exportFilename,
} from "./ExportMarkdownService";

const EVENTS = [
  makeEvent(0, null, { type: "init", init: { model: "claude-sonnet-5-5" } }),
  textEvent(1, "first question", "user"),
  textEvent(2, "part one"),
  toolCallEvent(3, "t1", "Read", { file_path: "/a.md" }, { kind: "read" }),
  textEvent(4, "part two"),
  textEvent(5, "secret thoughts", "thinking"),
  textEvent(6, "second question", "user"),
  textEvent(7, "final answer"),
];

describe("markdown export", () => {
  it("keeps only questions and answers and merges consecutive answer blocks", () => {
    expect(conversationTurns(EVENTS)).toEqual([
      { role: "user", text: "first question" },
      { role: "assistant", text: "part one\n\npart two" },
      { role: "user", text: "second question" },
      { role: "assistant", text: "final answer" },
    ]);
  });

  it("drops context the harness injected before a question", () => {
    const events = [
      textEvent(
        1,
        "<system-reminder>\nContents of MEMORY.md …\n</system-reminder>",
        "user"
      ),
      textEvent(2, "real question", "user"),
      textEvent(3, "the answer"),
    ];
    expect(conversationTurns(events)).toEqual([
      { role: "user", text: "real question" },
      { role: "assistant", text: "the answer" },
    ]);
  });

  it("exports the last answer alone", () => {
    expect(buildExport(EVENTS, "last", "Chat")).toBe("final answer\n");
  });

  it("exports the whole conversation with a title and role headings", () => {
    const text = buildExport(EVENTS, "all", "Chat");
    expect(text).toBe(
      "# Chat\n\n## You\n\nfirst question\n\n## Assistant\n\npart one\n\npart two\n\n## You\n\nsecond question\n\n## Assistant\n\nfinal answer\n"
    );
    expect(text).not.toContain("secret thoughts");
  });

  it("returns null when there is nothing to export", () => {
    expect(
      buildExport([textEvent(1, "hi", "user")], "last", "Chat")
    ).toBeNull();
    expect(buildExport([], "all", "Chat")).toBeNull();
  });

  it("builds a safe filename", () => {
    const now = new Date("2026-10-20T12:00:00Z");
    expect(exportFilename("Fix: the /api bug!", "last", now)).toBe(
      "fix-the-api-bug-answer-2026-10-20.md"
    );
    expect(exportFilename("???", "all", now)).toBe(
      "session-conversation-2026-10-20.md"
    );
  });

  it("glues the pieces of an ACP answer as the chat does, so a list and bold stay whole", () => {
    const pieces = [
      "Steps:\n\n",
      "-",
      " ",
      "**",
      "bold",
      "**",
      " item\n",
      "- two",
    ];
    const events = [
      textEvent(1, "how", "user"),
      ...pieces.map((piece, index) => textEvent(2 + index, piece)),
    ];

    expect(conversationTurns(events, true)).toEqual([
      { role: "user", text: "how" },
      { role: "assistant", text: "Steps:\n\n- **bold** item\n- two" },
    ]);
    expect(buildExport(events, "last", "Chat", true)).toBe(
      "Steps:\n\n- **bold** item\n- two\n"
    );
  });

  it("still separates answer blocks a tool call splits, also for ACP", () => {
    const events = [
      textEvent(1, "first "),
      textEvent(2, "part"),
      toolCallEvent(3, "t1", "Read", {}, { kind: "read" }),
      textEvent(4, "second "),
      textEvent(5, "part"),
    ];

    expect(conversationTurns(events, true)).toEqual([
      { role: "assistant", text: "first part\n\nsecond part" },
    ]);
  });

  it("leaves a Claude export as it was: whole messages, blank line between", () => {
    const events = [textEvent(1, "one"), textEvent(2, "two")];

    expect(conversationTurns(events)).toEqual([
      { role: "assistant", text: "one\n\ntwo" },
    ]);
  });

  it("lists the names of the files a message carried", () => {
    const attached = makeEvent(1, {
      sessionUpdate: "user_message_chunk",
      content: { type: "text", text: "" },
      attachments: [
        { id: "att-1", name: "pixel.png", size: 4, mime: "image/png" },
        { id: "att-2", name: "doc.pdf", size: 8, mime: "application/pdf" },
      ],
    });
    const withText = makeEvent(2, {
      sessionUpdate: "user_message_chunk",
      content: { type: "text", text: "look" },
      attachments: [
        { id: "att-3", name: "notes.txt", size: 3, mime: "text/plain" },
      ],
    });
    const answer = textEvent(3, "done");

    expect(conversationTurns([attached, withText, answer])).toEqual([
      { role: "user", text: "- pixel.png\n- doc.pdf" },
      { role: "user", text: "look\n\n- notes.txt" },
      { role: "assistant", text: "done" },
    ]);
    const exported = buildExport([attached, answer], "all", "Chat");
    expect(exported).toContain("- pixel.png");
    expect(exported).toContain("- doc.pdf");
  });
});

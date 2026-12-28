import { describe, expect, it } from "vitest";
import {
  commandText,
  commandTexts,
  stripOutputFence,
  visibleText,
} from "./AcpContentUtils";

describe("stripOutputFence", () => {
  it("strips one enclosing fence", () => {
    expect(stripOutputFence("```\nhello\nworld\n```")).toBe("hello\nworld");
  });

  it("strips a fence with a language tag and a trailing newline", () => {
    expect(stripOutputFence("```console\nhi\n```\n")).toBe("hi");
  });

  it("strips only the outer fence", () => {
    expect(stripOutputFence("```\na\n```b\n```")).toBe("a\n```b");
  });

  it("leaves text without an enclosing fence alone", () => {
    expect(stripOutputFence("plain\noutput")).toBe("plain\noutput");
    expect(stripOutputFence("text\n```\ncode\n```")).toBe(
      "text\n```\ncode\n```"
    );
    expect(stripOutputFence("```\nunclosed")).toBe("```\nunclosed");
  });
});

describe("commandTexts", () => {
  it("lists every distinct command of the three fields in order", () => {
    expect(
      commandTexts({
        command: "ls -la",
        CommandLine: "npm test",
        cmd: ["git", "status"],
      })
    ).toEqual(["ls -la", "npm test", "git status"]);
    expect(commandTexts({ command: "ls", cmd: "ls" })).toEqual(["ls"]);
    expect(commandTexts({ command: ["git", "diff"] })).toEqual(["git diff"]);
    expect(commandTexts({ description: "only a description" })).toEqual([]);
    expect(commandTexts(null)).toEqual([]);
  });

  it("commandText is the first command or an empty string", () => {
    expect(commandText({ CommandLine: "ls", cmd: "pwd" })).toBe("ls");
    expect(commandText({ cmd: "pwd" })).toBe("pwd");
    expect(commandText({})).toBe("");
    expect(commandText(null)).toBe("");
  });
});

describe("visibleText", () => {
  it("shows hidden characters as escaped code points", () => {
    expect(visibleText("a\u202eb")).toBe("a\\u{202e}b");
    expect(visibleText("a\u200bb")).toBe("a\\u{200b}b");
    expect(visibleText("a\u0007b")).toBe("a\\u{7}b");
    expect(visibleText("line\nnext\ttab")).toBe("line\nnext\ttab");
    expect(visibleText("plain text")).toBe("plain text");
  });
});

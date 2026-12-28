import { describe, expect, it } from "vitest";
import type { AgentCommand } from "@/globals/ts/types/DataInterfaces";
import {
  applySuggestion,
  detectTrigger,
  matchCommands,
  matchFiles,
} from "./TriggersUtils";

describe("detectTrigger", () => {
  it("detects a / trigger only at the start of the draft", () => {
    expect(detectTrigger("/bug", 4)).toEqual({
      kind: "/",
      query: "bug",
      start: 0,
      end: 4,
    });
    expect(detectTrigger("/", 1)).toEqual({
      kind: "/",
      query: "",
      start: 0,
      end: 1,
    });
    expect(detectTrigger("hello /bug", 10)).toBeNull();
    expect(detectTrigger("/bug fix", 8)).toBeNull();
  });

  it("detects a file trigger at the start of a word", () => {
    expect(detectTrigger("look at @src/ap", 15)).toEqual({
      kind: "@",
      query: "src/ap",
      start: 8,
      end: 15,
    });
    expect(detectTrigger("@", 1)).toEqual({
      kind: "@",
      query: "",
      start: 0,
      end: 1,
    });
    expect(detectTrigger("mail me@host", 12)).toBeNull();
    expect(detectTrigger("@a b", 4)).toBeNull();
  });

  it("looks only before the caret", () => {
    expect(detectTrigger("see @abc def", 6)).toEqual({
      kind: "@",
      query: "a",
      start: 4,
      end: 6,
    });
  });
});

describe("applySuggestion", () => {
  it("replaces the trigger and puts the caret after the replacement", () => {
    const trigger = detectTrigger("look at @src/ap and more", 15)!;
    expect(
      applySuggestion("look at @src/ap and more", trigger, "@src/app.py ")
    ).toEqual({
      text: "look at @src/app.py  and more",
      caret: 20,
    });
    const slash = detectTrigger("/bu", 3)!;
    expect(applySuggestion("/bu", slash, "BODY")).toEqual({
      text: "BODY",
      caret: 4,
    });
  });
});

describe("matching", () => {
  it("ranks base-name matches before path matches and caps the list", () => {
    const paths = [
      "docs/app/readme.md",
      "src/app.py",
      "src/application/x.py",
      "other.txt",
    ];
    expect(matchFiles(paths, "app")).toEqual([
      "src/app.py",
      "docs/app/readme.md",
      "src/application/x.py",
    ]);
    expect(matchFiles(paths, "readme")).toEqual(["docs/app/readme.md"]);
    expect(
      matchFiles(
        Array.from({ length: 30 }, (_, i) => `f${i}.ts`),
        "f"
      )
    ).toHaveLength(8);
  });

  it("finds an agent command by name prefix first, then by name or description substring", () => {
    const command = (name: string, description = ""): AgentCommand => ({
      name,
      description,
      hint: null,
    });
    const list = [
      command("compact", "Compact the conversation"),
      command("review", "Review the changes"),
      command("revert", "Undo the last commit"),
    ];
    expect(matchCommands(list, "rev").map((item) => item.name)).toEqual([
      "review",
      "revert",
    ]);
    expect(
      matchCommands(list, "conversation").map((item) => item.name)
    ).toEqual(["compact"]);
    expect(matchCommands(list, "undo").map((item) => item.name)).toEqual([
      "revert",
    ]);
    expect(matchCommands(list, "zzz")).toEqual([]);
  });

  it("returns every command: the popup scrolls, nothing is cut", () => {
    const list = Array.from({ length: 24 }, (_, index) => ({
      name: `command-${String(index).padStart(2, "0")}`,
      description: "",
      hint: null,
    }));
    expect(matchCommands(list, "")).toHaveLength(24);
  });
});

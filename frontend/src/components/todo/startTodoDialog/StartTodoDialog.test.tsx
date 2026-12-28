// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import type { TodoItem } from "@/globals/ts/types/DataInterfaces";
import { pickOption, selectText } from "@/testing/select";
import StartTodoDialog from "./StartTodoDialog";

const TODO: TodoItem = {
  id: "tc-rethink",
  priority: 1,
  text: "raw",
  title: "Token cost rethink",
  see: "",
  sessions: [],
};
const CONNECTIONS: ConnectionInfo[] = [
  {
    id: "claude-pro",
    label: "Claude Pro",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["claude-sonnet-5-5"],
    efforts: { "claude-sonnet-5-5": ["low", "medium", "high", "default"] },
    available: true,
    reason: null,
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["deepseek-v4-flash"],
    available: true,
    reason: null,
  },
];

afterEach(cleanup);

function open() {
  const onConfirm = vi.fn();
  const onCancel = vi.fn();
  render(
    <StartTodoDialog
      todo={TODO}
      connections={CONNECTIONS}
      onConfirm={onConfirm}
      onCancel={onCancel}
    />
  );
  return { onConfirm, onCancel };
}

describe("StartTodoDialog", () => {
  it("confirms with the orchestrator and the first choice", () => {
    const { onConfirm } = open();
    expect(screen.getByText("Token cost rethink")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(onConfirm).toHaveBeenCalledWith({
      kind: "reasoning",
      model: "claude-pro|claude-sonnet-5-5",
      effort: "low",
    });
  });

  it("starts on the first choice and follows the picks until they are changed by hand", () => {
    const { onConfirm } = open();
    fireEvent.click(screen.getByRole("tab", { name: "Worker" }));
    // no per-kind default any more: the first model of the first connection
    expect(selectText("Model")).toBe("Claude Pro · claude-sonnet-5-5");
    pickOption("Model", "Claude Pro · claude-sonnet-5-5");
    pickOption("Effort", "Effort: High");
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(onConfirm).toHaveBeenCalledWith({
      kind: "worker",
      model: "claude-pro|claude-sonnet-5-5",
      effort: "high",
    });
  });

  it("cancels with the button and with Escape", () => {
    const { onCancel } = open();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onCancel).toHaveBeenCalledTimes(2);
  });
});

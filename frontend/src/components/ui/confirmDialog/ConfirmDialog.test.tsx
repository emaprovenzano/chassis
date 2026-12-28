// @vitest-environment jsdom
import { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ConfirmDialog from "./ConfirmDialog";

afterEach(() => {
  cleanup();
});

function renderDialog() {
  const onConfirm = vi.fn();
  const onCancel = vi.fn();
  render(
    <ConfirmDialog
      title="Close it?"
      body="Really."
      confirmLabel="Close"
      danger
      onConfirm={onConfirm}
      onCancel={onCancel}
    />
  );
  return {
    onConfirm,
    onCancel,
    dialog: screen.getByRole("alertdialog", { name: "Close it?" }),
  };
}

describe("ConfirmDialog", () => {
  it("renders in a portal on document.body and focuses the primary action", () => {
    const { dialog } = renderDialog();
    expect(dialog.closest(".modal-overlay")?.parentElement).toBe(document.body);
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Close" })
    );
  });

  it("has no close button: Cancel and Escape close it", () => {
    renderDialog();
    expect(screen.queryByRole("button", { name: "Dismiss" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Close" })?.textContent).toBe(
      "Close"
    );
  });

  it("confirms with Enter and cancels with Escape", () => {
    const { dialog, onConfirm, onCancel } = renderDialog();
    fireEvent.keyDown(dialog, { key: "Enter" });
    expect(onConfirm).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("does not confirm when Enter is pressed on Cancel", () => {
    const { onConfirm } = renderDialog();
    const cancel = screen.getByRole("button", { name: "Cancel" });
    cancel.focus();
    fireEvent.keyDown(cancel, { key: "Enter" });
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("traps Tab between its two buttons", () => {
    const { dialog } = renderDialog();
    const cancel = screen.getByRole("button", { name: "Cancel" });
    const confirm = screen.getByRole("button", { name: "Close" });
    confirm.focus();
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(document.activeElement).toBe(cancel);
    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(confirm);
  });

  it("cancels on a backdrop click", () => {
    const { dialog, onCancel } = renderDialog();
    fireEvent.mouseDown(dialog.parentElement as HTMLElement);
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("returns focus to the opener when it closes", () => {
    function Harness() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            opener
          </button>
          {open && (
            <ConfirmDialog
              title="Sure?"
              onConfirm={() => setOpen(false)}
              onCancel={() => setOpen(false)}
            />
          )}
        </>
      );
    }
    render(<Harness />);
    const opener = screen.getByRole("button", { name: "opener" });
    opener.focus();
    fireEvent.click(opener);
    expect(document.activeElement).not.toBe(opener);
    fireEvent.keyDown(screen.getByRole("alertdialog"), { key: "Escape" });
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(document.activeElement).toBe(opener);
  });
});

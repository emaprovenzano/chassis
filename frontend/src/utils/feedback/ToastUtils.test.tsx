// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { ToastContainer, toast } from "react-toastify";
import { afterEach, describe, expect, it, vi } from "vitest";
import "@/libs/lang/i18n";
import { showErrorToast, showInfoToast, showWarnToast } from "./ToastUtils";

// Wrap the real `toast` so the options it is given can be read.
vi.mock("react-toastify", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-toastify")>();
  return {
    ...actual,
    toast: Object.assign(vi.fn(actual.toast), actual.toast),
  };
});

function autoCloseOfLast(): unknown {
  return vi.mocked(toast).mock.calls.at(-1)?.[1]?.autoClose;
}

afterEach(() => {
  act(() => toast.dismiss());
  cleanup();
});

describe("ToastUtils", () => {
  it("shows the message in the shared Toast body, with a dismiss button", async () => {
    render(<ToastContainer />);
    act(() => showWarnToast("Careful"));

    expect((await screen.findByRole("status")).className).toContain(
      "toast--warn"
    );
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeTruthy();
  });

  it("runs the action of an error toast", async () => {
    const retry = vi.fn();
    render(<ToastContainer />);
    act(() => showErrorToast("Failed", { label: "Retry", onAction: retry }));

    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("keeps a toast with an action open, and closes the others by themselves", () => {
    act(() =>
      showInfoToast("Update ready", { label: "Open", onAction: vi.fn() })
    );
    expect(autoCloseOfLast()).toBe(false);

    act(() => showInfoToast("Just so you know"));
    expect(autoCloseOfLast()).toBe(5000);

    act(() => showErrorToast("Failed"));
    expect(autoCloseOfLast()).toBe(8000);
  });
});

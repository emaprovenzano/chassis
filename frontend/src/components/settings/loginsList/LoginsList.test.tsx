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
import { ApiError } from "@/api/config/apiClient";
import type { LoginInfo } from "@/globals/ts/types/ResInterfaces";
import { fetchLogins, revokeLogin } from "@/services/LoginsService";
import LoginsList from "./LoginsList";

vi.mock("@/services/LoginsService", () => ({
  fetchLogins: vi.fn(),
  revokeLogin: vi.fn(),
  revokeOtherLogins: vi.fn(),
}));

afterEach(cleanup);

const SESSIONS: LoginInfo[] = [
  {
    id: "aaaaaaaaaaaaaaaa",
    kind: "app",
    label: "chassis app",
    created: "2026-12-10T09:00:00+00:00",
    last_seen: new Date().toISOString(),
    current: true,
  },
  {
    id: "bbbbbbbbbbbbbbbb",
    kind: "browser",
    label: "Firefox · Linux",
    created: "2026-12-09T09:00:00+00:00",
    last_seen: new Date(Date.now() - 3_600_000).toISOString(),
    current: false,
  },
];

beforeEach(() => {
  vi.mocked(fetchLogins).mockReset().mockResolvedValue({ sessions: SESSIONS });
  vi.mocked(revokeLogin).mockReset().mockResolvedValue(undefined);
});

describe("LoginsList", () => {
  it("shows both sessions, the badge only on this one", async () => {
    render(<LoginsList />);

    expect(await screen.findByText("chassis app")).toBeTruthy();
    expect(screen.getByText("Firefox · Linux")).toBeTruthy();
    expect(screen.getByText("This window")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Sign out" })).toHaveLength(2);
  });

  it("signs out another session at once", async () => {
    render(<LoginsList />);

    const buttons = await screen.findAllByRole("button", { name: "Sign out" });
    fireEvent.click(buttons[1]);

    await waitFor(() =>
      expect(revokeLogin).toHaveBeenCalledWith("bbbbbbbbbbbbbbbb")
    );
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("asks first before signing out this session", async () => {
    render(<LoginsList />);

    const buttons = await screen.findAllByRole("button", { name: "Sign out" });
    fireEvent.click(buttons[0]);

    const dialog = screen.getByRole("alertdialog", {
      name: /Sign out this window/,
    });
    expect(revokeLogin).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Sign out" }));
    await waitFor(() =>
      expect(revokeLogin).toHaveBeenCalledWith("aaaaaaaaaaaaaaaa")
    );
  });

  it("tells the section how many sessions are not this one", async () => {
    const onCount = vi.fn();
    render(<LoginsList onCount={onCount} />);

    await waitFor(() => expect(onCount).toHaveBeenLastCalledWith(1));
  });

  it("reloads the list when the session was already gone (404), with no error", async () => {
    vi.mocked(revokeLogin).mockRejectedValueOnce(
      new ApiError(404, "gone", { detail: { code: "LOGIN_NOT_FOUND" } })
    );
    render(<LoginsList />);

    const buttons = await screen.findAllByRole("button", { name: "Sign out" });
    fireEvent.click(buttons[1]);

    await waitFor(() => expect(fetchLogins).toHaveBeenCalledTimes(2));
    expect(screen.queryByText(/Could not change the sign-ins/)).toBeNull();
    expect(screen.getByText("Firefox · Linux")).toBeTruthy();
  });
});

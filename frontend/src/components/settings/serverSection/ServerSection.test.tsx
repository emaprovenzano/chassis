// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchLogins, revokeOtherLogins } from "@/services/LoginsService";
import { fetchWorkingSessions } from "@/services/ServerService";
import ServerSection from "./ServerSection";

vi.mock("@/services/ServerService", () => ({
  fetchWorkingSessions: vi.fn(),
  shutdownServer: vi.fn(),
}));
vi.mock("@/services/LoginsService", () => ({
  fetchLogins: vi.fn(),
  revokeLogin: vi.fn(),
  revokeOtherLogins: vi.fn(),
}));

afterEach(cleanup);

beforeEach(() => {
  vi.mocked(fetchWorkingSessions)
    .mockReset()
    .mockResolvedValue({ sessions: [] });
  vi.mocked(revokeOtherLogins).mockReset().mockResolvedValue({ ended: 0 });
  vi.mocked(fetchLogins)
    .mockReset()
    .mockResolvedValue({
      sessions: [
        {
          id: "aaaaaaaaaaaaaaaa",
          kind: "app",
          label: "chassis app",
          created: "2026-12-10T09:00:00+00:00",
          last_seen: new Date().toISOString(),
          current: true,
        },
      ],
    });
});

describe("ServerSection sign-ins", () => {
  it("keeps 'sign out all others' disabled when this is the only session", async () => {
    render(<ServerSection />);

    expect(await screen.findByText("chassis app")).toBeTruthy();
    const button = screen.getByRole("button", {
      name: "Sign out all others",
    }) as HTMLButtonElement;
    await waitFor(() => expect(button.disabled).toBe(true));
  });
});

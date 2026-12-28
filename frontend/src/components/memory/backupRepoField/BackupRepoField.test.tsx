// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import BackupRepoField from "./BackupRepoField";

const sshKey = vi.hoisted(() => vi.fn());
vi.mock("@/services/MemoryService", () => ({ fetchSshKey: sshKey }));

afterEach(() => {
  cleanup();
  sshKey.mockReset();
});

function Harness({ start }: { start: string }) {
  const [value, setValue] = useState(start);
  const reset = vi.fn();
  return (
    <BackupRepoField
      id="repo"
      value={value}
      onChange={setValue}
      check={{ state: { kind: "idle" }, run: vi.fn(), reset }}
    />
  );
}

const input = () => screen.getByRole("textbox") as HTMLInputElement;

describe("BackupRepoField", () => {
  it("rewrites a recognisable address when the other tab is clicked, both ways", async () => {
    sshKey.mockResolvedValue({ present: true });
    render(<Harness start="https://github.com/me/mem" />);
    fireEvent.click(screen.getByRole("tab", { name: "SSH" }));
    expect(input().value).toBe("git@github.com:me/mem.git");
    fireEvent.click(screen.getByRole("tab", { name: "HTTPS" }));
    expect(input().value).toBe("https://github.com/me/mem.git");
  });

  it("keeps an address it cannot convert and only switches the tab", () => {
    sshKey.mockResolvedValue({ present: true });
    render(<Harness start="/srv/backups/mem.git" />);
    fireEvent.click(screen.getByRole("tab", { name: "SSH" }));
    expect(input().value).toBe("/srv/backups/mem.git");
    expect(input().placeholder).toBe("git@github.com:you/chassis-memory.git");
    expect(
      screen.getByRole("tab", { name: "SSH" }).getAttribute("aria-selected")
    ).toBe("true");
  });

  it("says so when the SSH tab finds no key", async () => {
    sshKey.mockResolvedValue({ present: false });
    render(<Harness start="" />);
    fireEvent.click(screen.getByRole("tab", { name: "SSH" }));
    expect(await screen.findByText(/No SSH key found/)).toBeTruthy();
  });

  it("is quiet about keys when one is there", async () => {
    sshKey.mockResolvedValue({ present: true });
    render(<Harness start="" />);
    fireEvent.click(screen.getByRole("tab", { name: "SSH" }));
    await vi.waitFor(() => expect(sshKey).toHaveBeenCalled());
    expect(screen.queryByText(/No SSH key found/)).toBeNull();
  });
});

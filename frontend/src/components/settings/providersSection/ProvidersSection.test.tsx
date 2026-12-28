// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  fetchHarnessUpdates,
  fetchPresets,
  keyringStatus,
  listHarnesses,
} from "@/services/SessionsService";
import { setLanguage } from "@/libs/lang/i18n";
import type {
  ConnectionInfo,
  HarnessUpdate,
} from "@/globals/ts/types/ResInterfaces";
import ProvidersSection from "./ProvidersSection";

vi.mock("@/services/SessionsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/SessionsService")>()),
  fetchHarnessUpdates: vi.fn(),
  removeConnection: vi.fn(),
  fetchPresets: vi.fn(),
  keyringStatus: vi.fn(),
  listHarnesses: vi.fn(),
}));

vi.mock("@/hooks/useUpdatesVersion", () => ({
  useUpdatesVersion: () => undefined,
}));

const CONNECTION: ConnectionInfo = {
  id: "opencode",
  label: "OpenCode",
  harness: "opencode",
  harness_label: "OpenCode",
  models: ["opencode-go/deepseek-v4.1-flash"],
  available: true,
  reason: null,
};

const UPDATE: HarnessUpdate = {
  harness: "opencode",
  label: "OpenCode",
  installed: "2.4.4",
  latest: "2.4.5",
  available: true,
  method: "native",
  command: ["opencode", "upgrade"],
  status: "idle",
};

const BANNER = "New version available (2.4.5) - current (2.4.4)";

function deferred() {
  let resolve!: (rows: HarnessUpdate[]) => void;
  const promise = new Promise<HarnessUpdate[]>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

beforeEach(async () => {
  await setLanguage("en");
  vi.mocked(fetchHarnessUpdates).mockReset().mockResolvedValue([]);
  vi.mocked(fetchPresets).mockReset().mockResolvedValue([]);
  vi.mocked(keyringStatus)
    .mockReset()
    .mockResolvedValue({ available: true, kind: null, reason: null });
  vi.mocked(listHarnesses).mockReset().mockResolvedValue([]);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ProvidersSection focus from the update toast", () => {
  it("opens the modal after the update rows are read, with its banner", async () => {
    const read = deferred();
    vi.mocked(fetchHarnessUpdates).mockReturnValue(read.promise);
    render(
      <ProvidersSection
        connections={[CONNECTION]}
        settings={null}
        focusConnection="opencode"
        onSaved={vi.fn()}
      />
    );

    // Nothing open while the rows are missing: in the same commit as Settings the child portal
    // would sit under it, and the banner would be null.
    expect(screen.queryByText(BANNER)).toBeNull();

    read.resolve([UPDATE]);

    expect(await screen.findByText(BANNER)).toBeTruthy();
  });

  it("opens nothing without a connection to focus", async () => {
    render(
      <ProvidersSection
        connections={[CONNECTION]}
        settings={null}
        onSaved={vi.fn()}
      />
    );

    expect(await screen.findByText("OpenCode")).toBeTruthy();
    expect(screen.queryByText(BANNER)).toBeNull();
    expect(screen.queryByText("Edit OpenCode")).toBeNull();
  });
});

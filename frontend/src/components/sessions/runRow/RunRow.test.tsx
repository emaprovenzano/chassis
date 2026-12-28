// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { ModelLabelsProvider } from "@/contexts/ModelLabelsContext";
import RunRow from "./RunRow";
import { makeRun } from "@/testing/runs";

afterEach(cleanup);

const RUN: RunSummary = makeRun({
  run_id: "S-1",
  task: "S-00038",
  kind: "session",
  connection: "claude-pro",
  model: "sonnet",
  cwd: "/tmp/project",
  status: "idle",
  started_at: "2026-10-27T10:00:00+00:00",
  repo: null,
  branch: null,
  pid: null,
  ended_at: null,
  parent: null,
  effective_status: "idle",
  elapsed_s: 0,
  now: null,
  cost_usd: null,
  num_turns: null,
});

it("shows a link badge with the pending count when the session is in a channel", () => {
  render(
    <RunRow
      run={RUN}
      selected={false}
      fetchedAt={0}
      nowMs={0}
      onSelect={() => undefined}
      channel={{ pending: 3 }}
    />
  );
  expect(screen.getByLabelText("3 messages waiting in a channel")).toBeTruthy();
});

it("shows an open-channel badge without a count when nothing is pending", () => {
  render(
    <RunRow
      run={RUN}
      selected={false}
      fetchedAt={0}
      nowMs={0}
      onSelect={() => undefined}
      channel={{ pending: 0 }}
    />
  );
  expect(screen.getByLabelText("Open channel")).toBeTruthy();
});

function row(run: Partial<RunSummary>) {
  return render(
    <RunRow
      run={{ ...RUN, ...run }}
      selected={false}
      fetchedAt={0}
      nowMs={60_000}
      onSelect={() => undefined}
    />
  );
}

it("shows only the type and the short model on the second line", () => {
  const { container } = row({
    session_kind: "reasoning",
    model: "opencode-go/kimi-k3",
    elapsed_s: 125,
    cost_usd: 0.42,
    now: "reading files",
  });

  expect(container.querySelector(".l2__what")?.textContent).toBe(
    "Lead · kimi-k3"
  );
  expect(container.textContent).not.toContain("0.42");
  expect(container.textContent).not.toContain("reading files");
  expect(container.textContent).not.toMatch(/\d:\d\d/);
});

it("shows only the model when an old session has no type, also an external one", () => {
  const old = row({ session_kind: undefined, model: "sonnet" });
  expect(old.container.querySelector(".l2__what")?.textContent).toBe("sonnet");
  cleanup();

  const external = row({ kind: "external", model: "claude-haiku-5-5" });
  expect(external.container.querySelector(".l2__what")?.textContent).toBe(
    "claude-haiku-5-5"
  );
});

it("marks a worker that sent its final report and waits for the check", () => {
  expect(row({}).container.textContent).not.toContain("report sent");
  cleanup();
  expect(row({ done_pending_check: true }).container.textContent).toContain(
    "Report sent"
  );
});

it("puts the whole title in the tooltip of the row", () => {
  const long = "A title much longer than the row can ever show, "
    .repeat(3)
    .trim();
  const { container } = row({ title: long });

  expect(container.querySelector(".list-row")?.getAttribute("title")).toBe(
    long
  );
});

it("names the model as the provider does", () => {
  const { container } = render(
    <ModelLabelsProvider
      value={{ "claude-pro": { "claude-haiku-5-5": "Haiku 5.5" } }}
    >
      <RunRow
        run={{
          ...RUN,
          session_kind: "reasoning",
          model: "claude-haiku-5-5",
        }}
        selected={false}
        fetchedAt={0}
        nowMs={0}
        onSelect={() => undefined}
      />
    </ModelLabelsProvider>
  );

  expect(container.querySelector(".l2__what")?.textContent).toBe(
    "Lead · Haiku 5.5"
  );
});

it("labels a live session that has not had a turn New, not Done", () => {
  const { container } = row({ status: "idle", effective_status: "idle" });
  expect(container.querySelector(".l2 .badge")?.textContent).toBe("New");
  expect(container.textContent).not.toContain("Done");
});

it("labels a live session that has answered and is read Open", () => {
  const { container } = row({
    status: "idle",
    effective_status: "idle",
    last_result_seq: 7,
  });
  expect(container.querySelector(".l2 .badge")?.textContent).toBe("Open");
});

it("shows Your turn when the answered session has an unread turn", () => {
  const { container } = render(
    <RunRow
      run={{
        ...RUN,
        status: "idle",
        effective_status: "idle",
        last_result_seq: 7,
      }}
      selected={false}
      fetchedAt={0}
      nowMs={60_000}
      yourTurn
      onSelect={() => undefined}
    />
  );
  expect(container.querySelector(".l2 .badge")?.textContent).toBe("Your turn");
});

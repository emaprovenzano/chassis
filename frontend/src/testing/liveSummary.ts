import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { makeRun } from "./runs";

/**
 * The live summary of a real run, sanitised: its two
 * background children end when the parent resumes after the turn end. The log lines are the
 * backend fixture `backend/tests/fixtures/agents/opencode-live-summary.jsonl`.
 */
export const OPENCODE_LIVE_SUMMARY: RunSummary = makeRun({
  run_id: "S-20261205-123159-c58a",
  task: "Count the files of src/main and src/test with two subagents",
  title: "Count the files of src/main and src/test with two subagents",
  kind: "session",
  connection: "opencode",
  harness: "opencode",
  model: "opencode-go/deepseek-v4.1-flash",
  cwd: "/home/you/projects/shop",
  status: "idle",
  effective_status: "idle",
  live: true,
  started_at: "2026-12-05T12:32:01+00:00",
  subagents: [
    {
      tool_use_id: "call_fc8b9e9d109c42e89e667c34",
      name: "explore",
      description: "Count files in src/main",
      status: "done",
      started_seq: 14,
      started_at: "2026-12-05T12:32:06.154387+00:00",
      ended_at: "2026-12-05T12:32:14.298414+00:00",
    },
    {
      tool_use_id: "call_785b3688b8b44f5d839849b8",
      name: "explore",
      description: "Count files in src/test",
      status: "done",
      started_seq: 15,
      started_at: "2026-12-05T12:32:07.646091+00:00",
      ended_at: "2026-12-05T12:32:14.298414+00:00",
    },
  ],
});

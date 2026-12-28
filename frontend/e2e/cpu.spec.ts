import {
  expect,
  expectNoOverflow,
  login,
  projectId,
  test,
  writeRun,
} from "./fixtures";

/**
 * What an idle chassis costs the renderer, measured with the CDP
 * performance counters instead of guessed. Three projects are mounted, nothing runs, and the
 * window sits still for a minute: TaskDuration over that minute is the share of one core.
 */

interface Metrics {
  [name: string]: number;
}

/** One CDP session for the whole measurement: enabling it resets the counters. */
async function performanceSession(
  page: import("@playwright/test").Page
): Promise<{
  read: () => Promise<Metrics>;
  close: () => Promise<void>;
}> {
  const session = await page.context().newCDPSession(page);
  await session.send("Performance.enable");
  return {
    read: async () => {
      const { metrics } = (await session.send("Performance.getMetrics")) as {
        metrics: Array<{ name: string; value: number }>;
      };
      return Object.fromEntries(metrics.map((item) => [item.name, item.value]));
    },
    close: () => session.detach(),
  };
}

const IDLE_S = Number(process.env.CHASSIS_CPU_IDLE_S ?? 60);

test("an idle window with three projects costs little of one core", async ({
  page,
}) => {
  test.setTimeout(180_000);
  await login(page);
  // three projects, each mounted in its own frame
  for (const name of ["alpha", "beta", "gamma"]) {
    const id = await projectId(page, name);
    await page.goto(`/p/${id}`);
    await expect(
      page.getByRole("tab", { name: new RegExp(name) })
    ).toBeVisible();
  }
  await page.waitForTimeout(5000); // the mount burst
  await expectNoOverflow(
    page.frameLocator(".shell__frame:not([hidden])").last()
  );

  const session = await performanceSession(page);
  const before = await session.read();
  await page.waitForTimeout(IDLE_S * 1000);
  const after = await session.read();
  await session.close();

  const delta = (name: string) => (after[name] ?? 0) - (before[name] ?? 0);
  const percent = (value: number) => (value / IDLE_S) * 100;
  const report = {
    idleSeconds: IDLE_S,
    frames: page.frames().length - 1,
    taskPct: Number(percent(delta("TaskDuration")).toFixed(2)),
    scriptPct: Number(percent(delta("ScriptDuration")).toFixed(2)),
    layoutPct: Number(percent(delta("LayoutDuration")).toFixed(2)),
    stylePct: Number(percent(delta("RecalcStyleDuration")).toFixed(2)),
    tasks: delta("Tasks"),
    scriptMs: Math.round(delta("ScriptDuration") * 1000),
  };
  console.log("CPU", JSON.stringify(report));
  // the target of the task: chassis' idle renderer under 2 % of a core
  expect(report.taskPct).toBeLessThan(2);
});

test("a session that is working costs little more (the pulsing badge)", async ({
  page,
}) => {
  test.setTimeout(180_000);
  await login(page);
  writeRun("alpha", "S-1", { task: "S-00010", status: "running", live: true });
  const id = await projectId(page, "alpha");
  await page.goto(`/p/${id}`);
  await expect(
    page
      .frameLocator(".shell__frame:not([hidden])")
      .first()
      .getByRole("option", { name: /S-00010/ })
  ).toBeVisible();
  await page.waitForTimeout(5000);

  const session = await performanceSession(page);
  const before = await session.read();
  await page.waitForTimeout(IDLE_S * 1000);
  const after = await session.read();
  await session.close();

  const taskPct = Number(
    (((after["TaskDuration"] ?? 0) - (before["TaskDuration"] ?? 0)) / IDLE_S) *
      100
  );
  console.log(
    "CPU",
    JSON.stringify({ runningSession: true, idleSeconds: IDLE_S, taskPct })
  );
  expect(taskPct).toBeLessThan(3);
});

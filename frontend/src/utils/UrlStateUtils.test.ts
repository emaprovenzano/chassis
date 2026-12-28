import { describe, expect, it } from "vitest";
import {
  formatLocation,
  HOME_LOCATION,
  parseLocation,
  sameRoute,
  type UiLocation,
} from "./UrlStateUtils";

function loc(patch: Partial<UiLocation>): UiLocation {
  return { ...HOME_LOCATION, ...patch };
}

describe("urlState", () => {
  it("formats the home location as a bare hash", () => {
    expect(formatLocation(HOME_LOCATION)).toBe("/");
    expect(parseLocation("")).toEqual(HOME_LOCATION);
    expect(parseLocation("/")).toEqual(HOME_LOCATION);
  });

  it.each([
    loc({ runId: "20261020-094701-S-00001" }),
    loc({ recap: true }),
    loc({ recap: true, runId: "r1", backToRecap: true }),
    loc({
      viewer: { kind: "file", path: "demo-api/src/a b/é.py" },
      runId: "r1",
      tab: "files",
    }),
    loc({
      viewer: { kind: "memory", path: "areas/f1-workbench.md" },
    }),
  ])("round-trips %j", (location) => {
    expect(parseLocation(formatLocation(location))).toEqual(location);
  });

  it("ignores unknown tabs, the old panel parameters and broken escapes", () => {
    expect(parseLocation("/s/r1?tab=nope&pm=weird").tab).toBe("sessions");
    expect(parseLocation("/s/r1?rp=1&pm=diff&pr=w-2&dr=api&dh=main")).toEqual({
      ...HOME_LOCATION,
      runId: "r1",
    });
    expect(parseLocation("/file/%E0%A4%A").viewer).toBeNull();
    expect(parseLocation("/unknown/thing")).toEqual(HOME_LOCATION);
  });

  it("treats parameter-only changes as the same route", () => {
    expect(sameRoute("/s/r1", "/s/r1?tab=files")).toBe(true);
    expect(sameRoute("/s/r1", "/s/r2")).toBe(false);
  });

  it("round-trips the init screen of a todo and ignores a broken one", () => {
    const location = loc({
      todoStart: {
        id: "access-simplify",
        kind: "worker",
        model: "deepseek|deepseek-v4-flash",
        effort: "low",
      },
    });
    const hash = formatLocation(location);
    expect(hash).toBe(
      "/todo/access-simplify/start?ki=worker&mo=deepseek%7Cdeepseek-v4-flash&ef=low"
    );
    expect(parseLocation(hash)).toEqual(location);
    expect(
      parseLocation("/todo/x/start?ki=nonsense&mo=a").todoStart
    ).toBeNull();
    expect(parseLocation("/todo/x/start").todoStart).toBeNull();
    // an old link that names a role still opens the init screen, mapped to its kind
    expect(parseLocation("/todo/x/start?ro=docs&mo=a%7Cb").todoStart).toEqual({
      id: "x",
      kind: "worker",
      model: "a|b",
      effort: "default",
    });
    expect(
      parseLocation("/todo/x/start?ro=reasoning&mo=a%7Cb").todoStart
    ).toMatchObject({
      kind: "reasoning",
    });
  });

  it("does not keep the init screen once a session is open", () => {
    const hash = formatLocation(
      loc({
        runId: "S-1",
        todoStart: { id: "x", kind: "worker", model: "a|b", effort: "low" },
      })
    );
    expect(hash).toBe("/s/S-1");
  });
});

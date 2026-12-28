import { describe, expect, it } from "vitest";
import i18n from "@/libs/lang/i18n";
import { makeRun } from "@/testing/runs";
import {
  channelTitle,
  channelTopic,
  eventSides,
  memberLine,
  roleLabel,
} from "@/utils/ChannelLabelUtils";

const t = (key: string) => i18n.t(key);

describe("ChannelLabelUtils", () => {
  it("labels the known kinds and an unknown one", () => {
    expect(roleLabel("reasoning", t)).toBe("Lead");
    expect(roleLabel("worker", t)).toBe("Worker");
    expect(roleLabel("other", t)).toBe("Session");
    expect(roleLabel(undefined, t)).toBe("Session");
  });

  it("titles a lead to its worker with the worker's spec heading", () => {
    const opener = { id: "S-1", kind: "reasoning", title: "Plan and delegate" };
    const other = { id: "S-2", kind: "worker", title: "S-00001 — Item search" };
    expect(channelTitle(opener, other, t)).toBe(
      "Lead → Worker: S-00001 — Item search"
    );
  });

  it("keeps the lead as the opener when the worker sent the message", () => {
    const sides = eventSides({
      kind: "message",
      from: "S-2",
      from_title: "S-00001 — Item search",
      from_kind: "worker",
      to: "S-1",
      to_title: "Plan and delegate",
      to_kind: "reasoning",
      text: "done",
    });
    expect(sides.opener.kind).toBe("reasoning");
    expect(channelTitle(sides.opener, sides.other, t)).toBe(
      "Lead → Worker: S-00001 — Item search"
    );
  });

  it("names both projects between two leads of different projects", () => {
    const opener = {
      id: "S-1",
      kind: "reasoning",
      title: "Lead A",
      project_name: "acme",
    };
    const other = {
      id: "S-2",
      kind: "reasoning",
      title: "Lead B",
      project_name: "petclinic",
    };
    expect(channelTitle(opener, other, t)).toBe(
      "Lead · acme → Lead · petclinic: Lead B"
    );
  });

  it("uses the opener's title when the worker's title is empty", () => {
    const opener = { id: "S-1", kind: "reasoning", title: "Plan and delegate" };
    const other = { id: "S-2", kind: "worker", title: "  " };
    expect(channelTopic(opener, other)).toBe("Plan and delegate");
    expect(channelTitle(opener, other, t)).toBe(
      "Lead → Worker: Plan and delegate"
    );
  });

  it("labels an unknown kind as Session", () => {
    const opener = { kind: "mystery", title: "Odd" };
    const other = { kind: "worker", title: "S-00001 — Item search" };
    expect(channelTitle(opener, other, t)).toBe(
      "Session → Worker: S-00001 — Item search"
    );
  });

  it("names a member with its model only when it is a run of this project", () => {
    const member = {
      id: "S-2",
      kind: "worker",
      title: "S-00001 — Item search",
    };
    const run = makeRun({
      run_id: "S-2",
      model: "opencode-go/deepseek-v4.1-flash",
    });
    expect(memberLine(member, run, t)).toBe(
      "Worker: S-00001 — Item search · deepseek-v4.1-flash"
    );
    expect(memberLine(member, undefined, t)).toBe(
      "Worker: S-00001 — Item search"
    );
    const otherProject = {
      kind: "reasoning",
      title: "Lead B",
      project_name: "petclinic",
    };
    expect(memberLine(otherProject, undefined, t)).toBe(
      "Lead · petclinic: Lead B"
    );
  });
});

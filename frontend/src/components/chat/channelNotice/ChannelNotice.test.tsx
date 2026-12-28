// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ChannelEvent } from "@/globals/ts/types/DataInterfaces";
import { clockTime } from "@/utils/DayGroupUtils";
import ChannelNotice from "./ChannelNotice";

afterEach(cleanup);

const NOTICE: ChannelEvent = {
  kind: "system",
  message_id: 3,
  channel_id: "ch-1",
  from: "S-2",
  from_title: "S-00001 — Item search",
  from_kind: "worker",
  to: "S-1",
  to_title: "Plan and delegate",
  to_kind: "reasoning",
  text: "worker S-00001 — Item search ended its turn without a final report. Its last message: none",
  status: "pending",
  created_at: "2026-12-01T10:00:00Z",
};

describe("ChannelNotice", () => {
  it("shows the text, the time and the Queued chip while pending, with no buttons", () => {
    render(<ChannelNotice item={NOTICE} />);
    expect(screen.getByText(NOTICE.text as string)).toBeTruthy();
    expect(
      screen.getByText(clockTime(NOTICE.created_at as string))
    ).toBeTruthy();
    expect(screen.getByText("Queued")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows no Queued chip once delivered", () => {
    render(<ChannelNotice item={{ ...NOTICE, status: "delivered" }} />);
    expect(screen.queryByText("Queued")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(NOTICE.text as string)).toBeTruthy();
  });
});

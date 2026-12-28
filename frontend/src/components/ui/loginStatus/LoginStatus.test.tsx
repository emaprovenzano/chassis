// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import LoginStatus from "./LoginStatus";

afterEach(cleanup);

describe("LoginStatus", () => {
  it("names the plan next to the state, never the account", () => {
    render(
      <LoginStatus
        state="ok"
        kind="account"
        detail="claude.ai · Pro"
        expires="2026-12-23T10:00:00Z"
      />
    );
    const text = document.body.textContent ?? "";
    expect(text).toContain("Account claude.ai · Pro");
    expect(text).toContain("Signed in, valid until");
  });

  it("says API key when the agent uses one", () => {
    render(<LoginStatus state="ok" kind="api_key" />);
    expect(screen.getByText(/API key/)).toBeTruthy();
  });

  it("names the Console providers", () => {
    render(
      <LoginStatus
        state="ok"
        kind="providers"
        detail="ada / OpenCode · OpenCode Go"
      />
    );
    expect(screen.getByText(/ada \/ OpenCode · OpenCode Go/)).toBeTruthy();
  });

  it("asks to reconnect the Console when its login is gone, not to sign in from zero", () => {
    render(
      <LoginStatus
        state="signed_out"
        kind="console"
        command="opencode auth login"
      />
    );
    expect(screen.getByText(/Reconnect OpenCode to the Console/)).toBeTruthy();
    expect(screen.queryByText(/Not signed in/)).toBeNull();
  });
});

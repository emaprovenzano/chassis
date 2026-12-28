// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { rememberProjectName } from "@/services/ProjectNameService";
import TabStrip from "./TabStrip";

function renderStrip() {
  render(
    <TabStrip
      open={["demo-a526f8"]}
      active="demo-a526f8"
      projects={[]}
      live={{}}
      onSelect={vi.fn()}
      onClose={vi.fn()}
      onReorder={vi.fn()}
    />
  );
}

beforeEach(() => window.localStorage.clear());
afterEach(cleanup);

describe("TabStrip name before the project list is loaded", () => {
  it("never shows the project id", () => {
    renderStrip();

    expect(screen.queryByText("demo-a526f8")).toBeNull();
  });

  it("shows the last known name", () => {
    rememberProjectName("demo-a526f8", "demo");
    renderStrip();

    expect(screen.getByRole("tab", { name: /demo/ })).toBeTruthy();
    expect(screen.queryByText("demo-a526f8")).toBeNull();
  });
});

describe("TabStrip search", () => {
  it("has the search button at the right end and asks for the palette", () => {
    const onSearch = vi.fn();
    render(
      <TabStrip
        open={["demo-a526f8"]}
        active="demo-a526f8"
        projects={[]}
        live={{}}
        onSelect={vi.fn()}
        onClose={vi.fn()}
        onReorder={vi.fn()}
        onSearch={onSearch}
      />
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Search files, memory, chats, runs" })
    );
    expect(onSearch).toHaveBeenCalledTimes(1);
  });
});

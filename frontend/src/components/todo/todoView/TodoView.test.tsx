// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TodoItem } from "@/globals/ts/types/DataInterfaces";
import type { TodoBoard } from "@/globals/ts/types/ResInterfaces";
import TodoView from "./TodoView";
import { TodoProvider, type TodoApi } from "@/contexts/TodoContext";

const todo = (overrides: Partial<TodoItem>): TodoItem => ({
  id: "x",
  priority: 2,
  text: "raw",
  title: "A thing",
  see: "",
  sessions: [],
  ...overrides,
});

const BOARD: TodoBoard = {
  doing: [
    todo({
      id: "running",
      title: "In progress",
      priority: 1,
      sessions: ["S-7"],
    }),
  ],
  next: [todo({ id: "later", title: "Later thing", see: "specs/S-00031.md" })],
  next_total: 1,
  done: [
    todo({
      id: "shipped",
      title: "Shipped",
      priority: undefined,
      date: "2026-10-21",
      sessions: ["S-3"],
    }),
    todo({
      id: "plain",
      title: "Plain done",
      priority: undefined,
      date: "2026-10-20",
    }),
  ],
};

function renderView(overrides: Partial<TodoApi> = {}) {
  const api: TodoApi = {
    board: BOARD,
    error: null,
    refresh: vi.fn(),
    openTodo: vi.fn(),
    startFromTodo: vi.fn(),
    openRun: vi.fn(),
    todoForRun: () => null,
    ...overrides,
  };
  render(
    <TodoProvider value={api}>
      <TodoView />
    </TodoProvider>
  );
  return api;
}

afterEach(cleanup);

describe("TodoView", () => {
  it("lists Doing, Next and Done with Start session on open todos only", () => {
    const api = renderView();

    expect(screen.getByRole("region", { name: "Doing" })).toBeTruthy();
    expect(
      screen.getAllByRole("button", { name: /^Start session for/ })
    ).toHaveLength(2);
    const done = within(screen.getByRole("region", { name: "Done" }));
    expect(
      done.queryByRole("button", { name: /^Start session for/ })
    ).toBeNull();

    fireEvent.click(
      screen.getByRole("button", { name: "Start session for later" })
    );
    expect(api.startFromTodo).toHaveBeenCalledWith(BOARD.next[0]);
  });

  it("shows session references and opens them; todos without sessions show none", () => {
    const api = renderView();

    fireEvent.click(screen.getByRole("button", { name: "Open session S-3" }));
    expect(api.openRun).toHaveBeenCalledWith("S-3");
    expect(
      screen.getByRole("button", { name: "Open session S-7" })
    ).toBeTruthy();
    expect(
      screen.getAllByRole("button", { name: /^Open session/ })
    ).toHaveLength(2);
  });

  it("says it is loading and shows a load error", () => {
    renderView({ board: null });
    expect(screen.getByText("Loading todos…")).toBeTruthy();
    cleanup();
    renderView({ board: null, error: "Could not load the todo list" });
    expect(screen.getByText("Could not load the todo list")).toBeTruthy();
  });
});

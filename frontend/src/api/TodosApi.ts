import type { TodoItem } from "@/globals/ts/types/DataInterfaces";
import type { TodoBoard } from "@/globals/ts/types/ResInterfaces";
import { apiGet, apiPost } from "./config/apiClient";

function items(value: unknown): TodoItem[] {
  return Array.isArray(value) ? (value as TodoItem[]) : [];
}

export async function fetchTodos(): Promise<TodoBoard> {
  const raw = await apiGet<Partial<TodoBoard>>("/api/todos?done_limit=10");
  const board = raw && typeof raw === "object" ? raw : {};
  return {
    doing: items(board.doing),
    next: items(board.next),
    next_total:
      typeof board.next_total === "number"
        ? board.next_total
        : items(board.next).length,
    done: items(board.done),
  };
}

/** Record a session started from the todo; the first one moves it to Doing. */
export function addTodoSession(id: string, runId: string): Promise<TodoItem> {
  return apiPost<TodoItem>(`/api/todos/${encodeURIComponent(id)}/sessions`, {
    run_id: runId,
  });
}

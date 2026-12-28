import { createContext, useContext, type ReactNode } from "react";
import type { TodoItem } from "@/globals/ts/types/DataInterfaces";
import type { TodoBoard } from "@/globals/ts/types/ResInterfaces";

export interface TodoApi {
  board: TodoBoard | null;
  error: string | null;
  refresh: () => void;
  /** Show the Todo page. */
  openTodo: () => void;
  /** Ask which kind of session to start from this todo. */
  startFromTodo: (todo: TodoItem) => void;
  /** Open a run (a session started from a todo). */
  openRun: (runId: string) => void;
  /** Todo a session was started from, when any. */
  todoForRun: (runId: string) => TodoItem | null;
}

interface TodoProviderProps {
  value: TodoApi;
  children: ReactNode;
}

const TodoContext = createContext<TodoApi>({
  board: null,
  error: null,
  refresh: () => undefined,
  openTodo: () => undefined,
  startFromTodo: () => undefined,
  openRun: () => undefined,
  todoForRun: () => null,
});

export function TodoProvider({ value, children }: TodoProviderProps) {
  return <TodoContext.Provider value={value}>{children}</TodoContext.Provider>;
}

export function useTodo(): TodoApi {
  return useContext(TodoContext);
}

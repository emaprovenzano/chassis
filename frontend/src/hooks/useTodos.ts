import { useCallback, useEffect, useState } from "react";
import type { TodoBoard } from "@/globals/ts/types/ResInterfaces";
import { fetchTodos } from "@/services/TodosService";
import i18n from "@/libs/lang/i18n";

/** The project todo board, loaded once and again on ``refresh``. */
export function useTodos(): {
  board: TodoBoard | null;
  error: string | null;
  refresh: () => void;
} {
  const [board, setBoard] = useState<TodoBoard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let active = true;
    fetchTodos().then(
      (next) => {
        if (active) {
          setBoard(next);
          setError(null);
        }
      },
      (cause) => {
        if (active) {
          setError(
            cause instanceof Error && cause.message
              ? cause.message
              : i18n.t("common:todos.couldNotLoadThe")
          );
        }
      }
    );
    return () => {
      active = false;
    };
  }, [tick]);

  const refresh = useCallback(() => setTick((value) => value + 1), []);
  return { board, error, refresh };
}

import type { TodoItem } from "@/globals/ts/types/DataInterfaces";
import TodoRow from "@/components/todo/todoRow/TodoRow";
import { useTodo } from "@/contexts/TodoContext";
import "./TodoView.scss";
import { useTranslation } from "react-i18next";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import StatusText from "@/components/ui/statusText/StatusText";

function Group({
  label,
  items,
  startable,
  onStart,
  onOpenRun,
}: {
  label: string;
  items: TodoItem[];
  startable: boolean;
  onStart: (todo: TodoItem) => void;
  onOpenRun: (runId: string) => void;
}) {
  if (items.length === 0) {
    return null;
  }
  return (
    <section className="todo-group" aria-label={label}>
      <h2 className="todo-group__h">
        {label} <span className="mono">{items.length}</span>
      </h2>
      <div className="todo-list">
        {items.map((todo) => (
          <TodoRow
            key={todo.id}
            todo={todo}
            startable={startable}
            onStart={onStart}
            onOpenRun={onOpenRun}
          />
        ))}
      </div>
    </section>
  );
}

/** Center page: every open todo with a way to start a session on it, and the latest finished ones. */
export default function TodoView() {
  const { t } = useTranslation("todo");
  const { board, error, startFromTodo, openRun } = useTodo();
  return (
    <div className="todo-view">
      {error && <StatusText variant="panel-error">{error}</StatusText>}
      {!board && !error && (
        <EmptyState tone="loading">{t("todoView.loadingTodos")}</EmptyState>
      )}
      {board && (
        <>
          <Group
            label={t("todoView.doing")}
            items={board.doing}
            startable
            onStart={startFromTodo}
            onOpenRun={openRun}
          />
          <Group
            label={t("todoView.next")}
            items={board.next}
            startable
            onStart={startFromTodo}
            onOpenRun={openRun}
          />
          <Group
            label={t("todoView.done")}
            items={board.done}
            startable={false}
            onStart={startFromTodo}
            onOpenRun={openRun}
          />
          {board.doing.length + board.next.length + board.done.length === 0 && (
            <EmptyState>{t("todoView.noTodosYet")}</EmptyState>
          )}
        </>
      )}
    </div>
  );
}

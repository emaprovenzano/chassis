import { Play } from "@phosphor-icons/react";
import type { TodoItem } from "@/globals/ts/types/DataInterfaces";
import { useTranslation } from "react-i18next";
import Badge from "@/components/ui/badge/Badge";
import Button from "@/components/ui/button/Button";

interface TodoRowProps {
  todo: TodoItem;
  /** Show the Start session button (open todos only). */
  startable?: boolean;
  onStart?: (todo: TodoItem) => void;
  onOpenRun?: (runId: string) => void;
}

/** One todo: priority, id, title, where the details live, the sessions started from it. */
export default function TodoRow({
  todo,
  startable = false,
  onStart,
  onOpenRun,
}: TodoRowProps) {
  const { t } = useTranslation("todo");
  return (
    <div className="todo-row">
      {todo.priority ? (
        <span className={`todo-p todo-p${todo.priority}`}>
          P{todo.priority}
        </span>
      ) : (
        <span className="todo-p todo-p0">{todo.date?.slice(5) ?? "done"}</span>
      )}
      <span className="todo-id mono">{todo.id}</span>
      <span className="todo-title" title={todo.title}>
        {todo.title}
      </span>
      {todo.see && (
        <span className="todo-see mono" title={todo.see}>
          {todo.see}
        </span>
      )}
      {todo.sessions.length > 0 && (
        <span className="todo-sessions">
          {todo.sessions.map((runId) => (
            <Badge
              key={runId}
              mono
              title={t("todoRow.openSession", { id: runId })}
              aria-label={t("todoRow.openSession", { id: runId })}
              onClick={() => onOpenRun?.(runId)}
            >
              {runId}
            </Badge>
          ))}
        </span>
      )}
      {startable && (
        <Button
          size="sm"
          className="todo-start"
          aria-label={t("todoRow.startSessionFor", { id: todo.id })}
          onClick={() => onStart?.(todo)}
        >
          <Play className="ic" weight="fill" aria-hidden="true" />
          {t("common:general.startSession")}
        </Button>
      )}
    </div>
  );
}

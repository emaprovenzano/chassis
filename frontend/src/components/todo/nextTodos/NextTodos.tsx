import TodoRow from "@/components/todo/todoRow/TodoRow";
import { useTodo } from "@/contexts/TodoContext";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/button/Button";

export const NEXT_TODOS_SHOWN = 3;

/** Home block: the top open todos by priority, with a way to the whole list; starting happens on the Todo page. */
export default function NextTodos() {
  const { t } = useTranslation("todo");
  const { board, openTodo, openRun } = useTodo();
  const items = board
    ? [...board.doing, ...board.next].slice(0, NEXT_TODOS_SHOWN)
    : [];
  if (items.length === 0) {
    return null;
  }
  return (
    <section className="next-todos" aria-label={t("nextTodos.nextInTodo")}>
      <h2 className="next-todos__h">
        <span>{t("nextTodos.nextInTodo")}</span>
        <Button variant="link" onClick={openTodo}>
          {t("nextTodos.allTodos")}
        </Button>
      </h2>
      <div className="todo-list">
        {items.map((todo) => (
          <TodoRow key={todo.id} todo={todo} onOpenRun={openRun} />
        ))}
      </div>
    </section>
  );
}

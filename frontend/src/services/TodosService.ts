import type { TodoItem } from "@/globals/ts/types/DataInterfaces";
import { addTodoSession } from "@/api/TodosApi";
import i18n from "@/libs/lang/i18n";
import { showErrorToast } from "@/utils/feedback/ToastUtils";
export { fetchTodos } from "@/api/TodosApi";

/**
 * Store a session's reference in its todo. A failure is a toast with Retry (the session exists
 * either way); `onRetried` runs when a retry gets through.
 */
export async function linkTodoSession(
  todoId: string,
  runId: string,
  onRetried: () => void,
  message = i18n.t("home:homeScreen.todoLinkFailed", { id: todoId }),
  retried = false
): Promise<void> {
  try {
    await addTodoSession(todoId, runId);
    if (retried) {
      onRetried();
    }
  } catch {
    showErrorToast(message, {
      label: i18n.t("home:homeScreen.todoLinkRetry"),
      onAction: () =>
        void linkTodoSession(
          todoId,
          runId,
          onRetried,
          i18n.t("home:homeScreen.todoStillNotLinked"),
          true
        ),
    });
  }
}

const META_FOLDERS = ["specs", "knowledge", "ops", "prompts"];
const MEMORY_FOLDERS = ["areas", "topics", "people"];

/** Where the project keeps its repos and its meta dir, as the backend reports them. */
export interface ProjectLayout {
  name: string;
  /** Git repos relative to the project root; "." is the root itself. */
  repos: string[];
  /** Meta dir relative to the project root. */
  metaPath: string;
}

export function defaultLayout(name: string): ProjectLayout {
  return { name, repos: [], metaPath: ".chassis" };
}

/**
 * Project path for a todo's ``see`` reference, or ``null`` when it is not a file.
 * ``see`` is relative to the memory folder (``areas/x.md#Now``) or to a repo (``demo-api/src/a.py``).
 */
export function seeToProjectPath(
  see: string,
  layout: ProjectLayout
): string | null {
  const path = see.split("#", 1)[0].trim();
  if (!path || path.endsWith("/")) {
    return null;
  }
  const [first = ""] = path.split("/", 1);
  const prefixes = [
    ...layout.repos.filter((repo) => repo !== "."),
    layout.metaPath,
  ];
  if (prefixes.some((prefix) => path.startsWith(`${prefix}/`))) {
    return path;
  }
  if (META_FOLDERS.includes(first)) {
    return `${layout.metaPath}/${path}`;
  }
  if (MEMORY_FOLDERS.includes(first) || path.endsWith(".md")) {
    return `${layout.metaPath}/memory/${path}`;
  }
  return path;
}

/** First message of a session started from a todo; the user adds details after it. */
export function todoPrompt(todo: TodoItem, layout: ProjectLayout): string {
  const file = seeToProjectPath(todo.see, layout);
  const context = file ? `\nContext: @${file}` : "";
  return `Work on todo \`${todo.id}\`: ${todo.title}${context}\n\n`;
}

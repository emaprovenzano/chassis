import { useMemo } from "react";
import type {
  ConnectionInfo,
  RunSummary,
  TodoBoard,
} from "@/globals/ts/types/ResInterfaces";
import type { AttachmentInfo } from "@/globals/ts/types/DataInterfaces";
import { useTranslation } from "react-i18next";
import type { UiLocation } from "@/utils/UrlStateUtils";
import type { TodoStart } from "@/components/todo/startTodoDialog/StartTodoDialog";
import type { ProjectLayout } from "@/services/TodosService";
import NoRemoteBanner from "@/components/memory/noRemoteBanner/NoRemoteBanner";
import GatherContext from "@/components/home/gatherContext/GatherContext";
import NewSessionForm from "@/components/home/newSessionForm/NewSessionForm";
import PaneMessage from "@/components/globals/paneMessage/PaneMessage";
import Skeleton from "@/components/ui/skeleton/Skeleton";

interface HomeScreenProps {
  /** A run id in the URL that is not (yet) in the list: shows "not found" instead of the form. */
  selectedId: string | null;
  runsLoading: boolean;
  /** The todo the URL asks to start from, and the board it is looked up in. */
  startTarget: UiLocation["todoStart"];
  todoBoard: TodoBoard | null;
  todoError: string | null;
  refreshTodos: () => void;
  projectName: string;
  layout: ProjectLayout;
  userName: string;
  branch: string | null;
  needsYou: number;
  connections: ConnectionInfo[];
  connectionsLoading: boolean;
  onStarting?: (start: {
    text: string;
    agent: string;
    connection: string;
    attachments?: AttachmentInfo[];
  }) => void;
  onCreated: (run: RunSummary) => void;
  onStarted?: () => void;
  onStartFailed?: (message: string) => void;
  startError?: string | null;
  onCancelTodo: () => void;
  /** The "add a remote" link of the no-remote line. */
  onAddRemote: () => void;
  /** Whether this is a Trusted project: auto is offered only there. */
  trusted?: boolean;
}

/** The centre pane with nothing open: the new-session form, or its loading / not-found stand-ins. */
export default function HomeScreen({
  selectedId,
  runsLoading,
  startTarget,
  todoBoard,
  todoError,
  refreshTodos,
  projectName,
  layout,
  userName,
  branch,
  needsYou,
  connections,
  connectionsLoading,
  onStarting,
  onCreated,
  onStarted,
  onStartFailed,
  startError,
  onCancelTodo,
  onAddRemote,
  trusted = true,
}: HomeScreenProps) {
  const { t } = useTranslation("home");
  // The todo behind the init screen; unknown once the board is loaded (done, renamed) means no init screen.
  const todoStart = useMemo(() => {
    const found = startTarget
      ? [...(todoBoard?.doing ?? []), ...(todoBoard?.next ?? [])].find(
          (item) => item.id === startTarget.id
        )
      : undefined;
    return startTarget && found
      ? {
          todo: found,
          start: {
            kind: startTarget.kind as TodoStart["kind"],
            model: startTarget.model,
            effort: startTarget.effort,
          },
        }
      : null;
  }, [startTarget, todoBoard]);

  if (selectedId && runsLoading) {
    return <Skeleton label={t("common:general.loading")} rows={6} />;
  }
  if (selectedId) {
    return (
      <PaneMessage
        title={t("homeScreen.sessionNotFound")}
        hint={t("homeScreen.itMayHaveBeen")}
      />
    );
  }
  if (startTarget && !todoBoard && !todoError) {
    return <PaneMessage title={t("common:general.loading")} />;
  }
  return (
    <>
      <NoRemoteBanner onAddRemote={onAddRemote} />
      <GatherContext />
      <NewSessionForm
        key={todoStart?.todo.id ?? "home"}
        todo={todoStart?.todo ?? null}
        start={todoStart?.start ?? null}
        onCancelTodo={onCancelTodo}
        onTodoRelinked={refreshTodos}
        projectName={projectName}
        layout={layout}
        userName={userName}
        branch={branch}
        needsYou={needsYou}
        connections={connections}
        connectionsLoading={connectionsLoading}
        trusted={trusted}
        onStarting={onStarting}
        onStarted={onStarted}
        onStartFailed={onStartFailed}
        startError={startError}
        onCreated={(run) => {
          onCreated(run);
          if (startTarget) {
            onCancelTodo();
            refreshTodos();
          }
        }}
      />
    </>
  );
}

import "./SessionCard.scss";
import { useEffect, useRef, useState } from "react";
import { GitBranch } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import type { RepoInfo } from "@/globals/ts/types/DataInterfaces";
import type { RepoChanges } from "@/hooks/useRepoChanges";
import IconButton from "@/components/ui/iconButton/IconButton";
import Sections from "./Sections";

interface SessionCardProps {
  /** The open session; the card also stands on the new-session page, with no session yet. */
  run?: RunSummary;
  /** The project root: what "copy path" copies; the folder and editor open it. */
  projectRoot: string;
  repos: RepoInfo[];
  changes: Record<string, RepoChanges | undefined>;
  /** What a repo that is the project root ("." ) is called. */
  rootName: string;
  /** `docked`: a column beside the chat. `button`: a header button that opens the card over the chat. */
  variant: "docked" | "button";
  /** Open the diff modal on this repo and branch (`head` empty: the working tree). */
  onOpenDiff: (repo: string, head: string) => void;
}

/**
 * What is known about the open project beside the chat: its repos and
 * their changes, the subagents its agent launched, and two quick actions. The session's own
 * numbers (context, turns, cost) stay in the readout under the composer. Docked while the center
 * is roomy and no side panel is open; otherwise a header button opens the same card as a popover.
 * On the new-session page it stands with no session: no subagents, the repos and the actions.
 */
export default function SessionCard({ variant, ...props }: SessionCardProps) {
  const { t } = useTranslation("sessions");
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLDivElement>(null);
  const label = t("sessionCard.title");

  useEffect(() => {
    if (!open) {
      return;
    }
    function close(event: Event) {
      if (
        event.type === "keydown"
          ? (event as KeyboardEvent).key === "Escape"
          : !anchor.current?.contains(event.target as Node)
      ) {
        setOpen(false);
      }
    }
    document.addEventListener("keydown", close);
    document.addEventListener("mousedown", close);
    return () => {
      document.removeEventListener("keydown", close);
      document.removeEventListener("mousedown", close);
    };
  }, [open]);

  if (variant === "docked") {
    return (
      <aside className="session-card session-card--docked" aria-label={label}>
        <Sections {...props} />
      </aside>
    );
  }
  return (
    <div className="session-card__anchor" ref={anchor}>
      <IconButton
        on={open}
        onClick={() => setOpen((value) => !value)}
        aria-label={label}
        title={label}
        aria-expanded={open}
      >
        <GitBranch className="ic" aria-hidden="true" />
      </IconButton>
      {open && (
        <div
          className="session-card session-card--float"
          role="dialog"
          aria-label={label}
        >
          <Sections {...props} />
        </div>
      )}
    </div>
  );
}

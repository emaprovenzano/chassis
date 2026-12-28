import "./ProposalsView.scss";
import { useCallback, useEffect, useState } from "react";
import { diffLines } from "diff";
import {
  confirmProposal,
  fetchProposals,
  rejectProposal,
} from "@/services/MemoryService";
import type { UserProposal } from "@/globals/ts/types/DataInterfaces";
import { relativeTime } from "@/utils/RelativeTimeUtils";
import { useTranslation } from "react-i18next";
import Badge from "@/components/ui/badge/Badge";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";
import RowHint from "@/components/ui/rowHint/RowHint";
import { errorText } from "@/services/ApiErrorService";

interface ProposalsViewProps {
  tick: number;
  /** Called when the list changed (after a Confirm or Reject), so badges reload. */
  onChanged: () => void;
}

/** What the agent wants to change, as added and removed lines. */
export function ProposalDiff({
  before,
  after,
}: {
  before: string;
  after: string;
}) {
  const { t } = useTranslation("memory");
  const parts = diffLines(before, after);
  return (
    <pre className="prop-diff" aria-label={t("proposalsView.proposedChange")}>
      {parts.map((part, index) => (
        <span
          key={index}
          className={
            part.added ? "prop-add" : part.removed ? "prop-del" : "prop-same"
          }
        >
          {part.value
            .split("\n")
            .filter((line, at, all) => line !== "" || at < all.length - 1)
            .map(
              (line) =>
                `${part.added ? "+ " : part.removed ? "- " : "  "}${line}\n`
            )
            .join("")}
        </span>
      ))}
    </pre>
  );
}

/** Agent proposals for the user's memory: nothing changes until Confirm. */
export default function ProposalsView({ tick, onChanged }: ProposalsViewProps) {
  const { t } = useTranslation("memory");
  const [items, setItems] = useState<UserProposal[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(() => {
    fetchProposals().then(
      (list) => setItems(Array.isArray(list) ? list : []),
      () => setItems([])
    );
  }, []);

  useEffect(() => {
    load();
  }, [load, tick]);

  async function act(item: UserProposal, action: "confirm" | "reject") {
    setBusy(item.id);
    setError(null);
    try {
      await (action === "confirm"
        ? confirmProposal(item.id)
        : rejectProposal(item.id));
    } catch (cause) {
      setError(
        errorText(
          cause,
          action === "confirm"
            ? t("proposalsView.couldNotApply")
            : t("proposalsView.couldNotReject")
        )
      );
    } finally {
      setBusy(null);
      load();
      onChanged();
    }
  }

  if (items.length === 0) {
    return null;
  }
  return (
    <section
      className="prop-section"
      aria-label={t("proposalsView.proposalsForYourMemory")}
    >
      <h3 className="prop-title">
        {t("proposalsView.proposalsForYourMemory")}
      </h3>
      {error && (
        <StatusText variant="panel-error" role="alert">
          {error}
        </StatusText>
      )}
      <ul className="mem-list">
        {items.map((item) => (
          <li key={item.id} className={`mem-item${item.stale ? " dim" : ""}`}>
            <div className="mem-line">
              <span className="mem-subject">
                <Badge variant="accent">{t("shared.user")}</Badge>
                {item.tool} {item.path}
              </span>
              <RowHint className="mono">
                {relativeTime(item.created_at)}
              </RowHint>
            </div>
            <ProposalDiff before={item.before_text} after={item.after_text} />
            <div className="mem-actions">
              {item.stale ? (
                <Badge mono>{t("proposalsView.staleTheFileChanged")}</Badge>
              ) : (
                <Button
                  variant="primary"
                  size="sm"
                  disabled={busy === item.id}
                  onClick={() => void act(item, "confirm")}
                >
                  {t("common:general.confirm")}
                </Button>
              )}
              <Button
                size="sm"
                disabled={busy === item.id}
                onClick={() => void act(item, "reject")}
              >
                {t("proposalsView.reject")}
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

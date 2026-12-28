import "./ConventionsForm.scss";
import { useState, type ReactNode } from "react";
import { Plus, Trash } from "@phosphor-icons/react";
import Select from "@/components/ui/select/Select";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import { branchPreview } from "@/utils/BranchPreviewUtils";
import Button from "@/components/ui/button/Button";
import Card from "@/components/ui/card/Card";
import IconButton from "@/components/ui/iconButton/IconButton";

export type GitConventions = Record<string, string>;
export interface CheckRow {
  repo: string;
  cmd: string;
}

const BRANCHES = ["feat/{slug}", "{type}/{ticket}-{slug}", "main"];
/** Human wording of each value; the raw value stays visible next to it. */
const LABELS: Record<string, string> = {
  conventional: "settings:conventionsForm.conventionalCommits",
  free: "settings:conventionsForm.freeFormMessages",
  "no-ff": "settings:conventionsForm.keepTheBranchIn",
  ff: "settings:conventionsForm.straightLineNoMerge",
  squash: "settings:conventionsForm.oneCommitPerBranch",
  never: "settings:conventionsForm.neverStaysOnThis",
  "on-request": "settings:conventionsForm.onlyWhenIAsk",
};

function optionText(item: string): string {
  return LABELS[item] ? `${i18n.t(LABELS[item])} · ${item}` : item;
}

const CUSTOM = "__custom__";
const CHOICES: ReadonlyArray<{
  key: string;
  label: string;
  options: readonly string[];
}> = [
  {
    key: "commit_style",
    label: "settings:conventionsForm.commitMessages",
    options: ["conventional", "free"],
  },
  {
    key: "merge",
    label: "settings:conventionsForm.merge",
    options: ["no-ff", "ff", "squash"],
  },
  {
    key: "push",
    label: "common:general.push",
    options: ["never", "on-request"],
  },
];

const HINTS: Record<string, string> = {
  commit_style: "settings:conventionsForm.howCommitMessagesAre",
  merge: "settings:conventionsForm.howAFinishedBranch",
  push: "settings:conventionsForm.pushMeansSendingYour",
};

interface GitFormProps {
  value: GitConventions;
  onChange: (next: GitConventions) => void;
}

function withKey(
  value: GitConventions,
  key: string,
  text: string
): GitConventions {
  const next = { ...value };
  if (text) {
    next[key] = text;
  } else {
    delete next[key];
  }
  return next;
}

/** One rule as a row: its name and a line of help on the left, the choice on the right. */
function RuleRow({
  label,
  hint,
  children,
}: {
  label: string;
  hint: ReactNode;
  children: ReactNode;
}) {
  return (
    <li className="conv-rule">
      <div className="conv-rule__text">
        <span className="conv-rule__label">{label}</span>
        <span className="conv-rule__hint">{hint}</span>
      </div>
      <div className="conv-rule__control">{children}</div>
    </li>
  );
}

/** Branch names, commit style, merge and push: each can stay unset (then no rule is given). */
export function GitForm({ value, onChange }: GitFormProps) {
  const { t } = useTranslation("settings");
  const pattern = value.branch_pattern ?? "";
  const custom = pattern !== "" && !BRANCHES.includes(pattern);
  const [customMode, setCustomMode] = useState(custom);
  const showCustom = customMode || custom;
  return (
    <Card flush>
      <ul className="card-rows card-rows--list conv-rules">
        <RuleRow
          label={t("conventionsForm.branchNames")}
          hint={
            pattern !== "" && pattern !== "main" ? (
              <>
                {t("conventionsForm.exampleBranch")}{" "}
                <code className="mono">{branchPreview(pattern)}</code>
              </>
            ) : (
              t("conventionsForm.theNameAnAgent", { slug: "{slug}" })
            )
          }
        >
          <Select
            label={t("conventionsForm.branchNames")}
            value={showCustom ? CUSTOM : pattern}
            options={[
              { value: "", label: t("conventionsForm.notSet") },
              ...BRANCHES.map((item) => ({
                value: item,
                label:
                  item === "main"
                    ? t("conventionsForm.mainCommitOnMain")
                    : item,
              })),
              { value: CUSTOM, label: t("conventionsForm.custom") },
            ]}
            onChange={(next) => {
              if (next === CUSTOM) {
                setCustomMode(true);
                return;
              }
              setCustomMode(false);
              onChange(withKey(value, "branch_pattern", next));
            }}
          />
          {showCustom && (
            <input
              className="padd__input mono"
              aria-label={t("conventionsForm.customBranchPattern")}
              placeholder="{type}/{slug}"
              value={pattern}
              onChange={(event) =>
                onChange(
                  withKey(value, "branch_pattern", event.target.value.trim())
                )
              }
            />
          )}
        </RuleRow>
        {CHOICES.map(({ key, label, options: choices }) => (
          <RuleRow key={key} label={t(label)} hint={t(HINTS[key] ?? "")}>
            <Select
              label={t(label)}
              value={value[key] ?? ""}
              options={[
                { value: "", label: t("conventionsForm.notSet") },
                ...choices.map((item) => ({
                  value: item,
                  label: optionText(item),
                })),
              ]}
              onChange={(next) => onChange(withKey(value, key, next))}
            />
          </RuleRow>
        ))}
      </ul>
    </Card>
  );
}

interface ChecksFormProps {
  value: CheckRow[];
  onChange: (next: CheckRow[]) => void;
}

/** The definition of done per repo: a command each; chassis never runs them. */
export function ChecksForm({ value, onChange }: ChecksFormProps) {
  const { t } = useTranslation("settings");
  function setRow(index: number, patch: Partial<CheckRow>) {
    onChange(
      value.map((item, at) => (at === index ? { ...item, ...patch } : item))
    );
  }
  return (
    <>
      <Card flush>
        {value.length === 0 ? (
          <p className="conv-checks__empty">
            {t("conventionsForm.noChecksDefined")}
          </p>
        ) : (
          <div className="conv-checks">
            <div className="conv-checks__row conv-checks__row--head">
              <span>{t("conventionsForm.repoPath")}</span>
              <span>{t("conventionsForm.command")}</span>
              <span />
            </div>
            {value.map((row, index) => (
              <div className="conv-checks__row" key={index}>
                <input
                  className="padd__input mono"
                  aria-label={t("conventionsForm.repoPath")}
                  placeholder="backend"
                  value={row.repo}
                  onChange={(event) =>
                    setRow(index, { repo: event.target.value })
                  }
                />
                <input
                  className="padd__input mono"
                  aria-label={t("conventionsForm.command")}
                  placeholder="uv run pytest -q"
                  value={row.cmd}
                  onChange={(event) =>
                    setRow(index, { cmd: event.target.value })
                  }
                />
                <IconButton
                  aria-label={t("conventionsForm.removeCheck")}
                  title={t("conventionsForm.removeCheck")}
                  onClick={() =>
                    onChange(value.filter((_, at) => at !== index))
                  }
                >
                  <Trash className="ic" aria-hidden="true" />
                </IconButton>
              </div>
            ))}
          </div>
        )}
      </Card>
      <div className="conv-checks__foot">
        <Button onClick={() => onChange([...value, { repo: ".", cmd: "" }])}>
          <Plus className="ic" aria-hidden="true" />{" "}
          {t("conventionsForm.addCheck")}
        </Button>
        <span className="card__note">{t("conventionsForm.repoPathIsThe")}</span>
      </div>
    </>
  );
}

/** The conventions as lines: the set git rules and the checks (the confirmation of a new project). */
export function ConventionsSummary({
  git,
  checks,
}: {
  git: GitConventions;
  checks: CheckRow[];
}) {
  const { t } = useTranslation("settings");
  const rules = [
    { key: "branch_pattern", label: "settings:conventionsForm.branchNames" },
    ...CHOICES,
  ];
  return (
    <ul className="add-plan">
      {rules
        .filter(({ key }) => git[key])
        .map(({ key, label }) => (
          <li key={key}>
            {t(label)}: {optionText(git[key])}
          </li>
        ))}
      {checks
        .filter((row) => row.cmd.trim())
        .map((row, index) => (
          <li key={index}>
            <code className="mono">{row.repo || "."}</code>:{" "}
            <code className="mono">{row.cmd}</code>
          </li>
        ))}
    </ul>
  );
}

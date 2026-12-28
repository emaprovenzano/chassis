import "./TextDiff.scss";
import { computeLineDiff } from "@/utils/LineDiffUtils";
import { visibleText } from "@/utils/AcpContentUtils";
import { useTranslation } from "react-i18next";

interface TextDiffProps {
  oldText: string;
  newText: string;
}

/** The change of one edit: two texts compared line by line (the Edit tool card and the approval card). */
export default function TextDiff({ oldText, newText }: TextDiffProps) {
  const { t } = useTranslation("runs");
  const hunks = computeLineDiff(oldText, newText);

  if (hunks.length === 0) {
    return (
      <div className="diff">
        <div className="h">{t("textDiff.noChanges")}</div>
      </div>
    );
  }

  return (
    <div className="diff">
      {hunks.map((hunk) => (
        <div key={hunk.header}>
          <div className="h">{hunk.header}</div>
          {hunk.rows.map((row, index) => (
            <div
              key={`${hunk.header}-${index}`}
              className={`ln${row.kind === "add" ? " add" : row.kind === "del" ? " del" : ""}`}
            >
              <span>{row.oldLine ?? ""}</span>
              <span>{row.newLine ?? ""}</span>
              <span>{row.sign}</span>
              <span>{visibleText(row.text) || " "}</span>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

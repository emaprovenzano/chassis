import "./TrustItems.scss";
import type { TrustItem } from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import { visibleText } from "@/utils/AcpContentUtils";
import CodeBlock from "@/components/ui/codeBlock/CodeBlock";

/** The list of what trusting a folder covers: files as paths, checks as `repo: cmd` lines. */
export default function TrustItems({ items }: { items: TrustItem[] }) {
  const { t } = useTranslation("project");
  if (items.length === 0) {
    return (
      <p className="trust-items__empty">{t("addProjectModal.trust.empty")}</p>
    );
  }
  return (
    <ul className="trust-items">
      {items.map((item) =>
        item.kind === "file" ? (
          <li key={`file:${item.path}`} className="trust-items__item">
            <code className="mono">{visibleText(item.path)}</code>
          </li>
        ) : (
          <li key={`check:${item.repo}:${item.cmd}`}>
            <CodeBlock className="mono">
              {visibleText(`${item.repo}: ${item.cmd}`)}
            </CodeBlock>
          </li>
        )
      )}
    </ul>
  );
}

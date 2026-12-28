import "./GatherContext.scss";
import { useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import type {
  ContextEstimate,
  ContextItem,
  ContextPlan,
  ContextResult,
} from "@/globals/ts/types/ResInterfaces";
import {
  applyContextPlan,
  estimateContextApply,
  estimateContextPlan,
  fetchContextScan,
  makeContextPlan,
  saveContextSources,
} from "@/services/ContextService";
import { OpRes } from "@/utils/enums/ActionOps";
import Banner from "@/components/ui/banner/Banner";
import Button from "@/components/ui/button/Button";
import Field from "@/components/ui/field/Field";
import Modal from "@/components/ui/modal/Modal";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import Spinner from "@/components/ui/spinner/Spinner";

type Step = "scan" | "confirmPlan" | "planning" | "plan" | "applying" | "done";

const isNew = (item: ContextItem) =>
  item.state === "new" || item.state === "changed";

/**
 * The project home offers to gather the AI context a project already has: scan, then a
 * confirmation with the token estimate, then the plan, then a second confirmation before it is
 * applied. Files are only read; a model is asked only after a confirmation.
 */
export default function GatherContext() {
  const { t } = useTranslation("gather");
  const titleId = useId();
  const [items, setItems] = useState<ContextItem[] | null>(null);
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<Step>("scan");
  const [estimate, setEstimate] = useState<ContextEstimate | null>(null);
  const [plan, setPlan] = useState<ContextPlan | null>(null);
  const [results, setResults] = useState<ContextResult[]>([]);
  const [paths, setPaths] = useState("");

  useEffect(() => {
    let active = true;
    fetchContextScan().then(
      (scan) => {
        if (!active) return;
        setItems(scan.little ? scan.items : null);
        setPaths(scan.sources.join("\n"));
      },
      () => active && setItems(null)
    );
    return () => {
      active = false;
    };
  }, []);

  async function saveSources() {
    const scan = await saveContextSources(
      paths
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean)
    );
    if (scan !== OpRes.fail) {
      setItems(scan.items);
    }
  }

  async function toConfirmPlan() {
    const found = await estimateContextPlan();
    if (found === OpRes.fail) {
      return;
    }
    setEstimate(found);
    if (found.calls === 0) {
      await toPlan();
      return;
    }
    setStep("confirmPlan");
  }

  async function toPlan() {
    setStep("planning");
    const made = await makeContextPlan();
    const cost = made === OpRes.fail ? made : await estimateContextApply();
    if (made === OpRes.fail || cost === OpRes.fail) {
      setStep("scan");
      return;
    }
    setPlan(made);
    setEstimate(cost);
    setStep("plan");
  }

  async function apply() {
    setStep("applying");
    const applied = await applyContextPlan();
    if (applied === OpRes.fail) {
      setStep("plan");
      return;
    }
    setResults(applied.results);
    setStep("done");
  }

  const fresh = items?.filter(isNew) ?? [];
  // Nothing to gather (no file new or changed): no offer, a button that finds nothing is noise.
  if (items === null || (fresh.length === 0 && !open)) {
    return null;
  }

  function close() {
    setOpen(false);
    setStep("scan");
    setItems(null); // the context changed: the offer is gone until the next visit
  }

  const counts = results.reduce<Record<string, number>>(
    (sum, r) => ({ ...sum, [r.status]: (sum[r.status] ?? 0) + 1 }),
    {}
  );

  return (
    <>
      <Banner
        variant="info"
        role="note"
        action={
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              setOpen(true);
              setStep("scan");
            }}
          >
            {t("gatherContext.open")}
          </Button>
        }
      >
        {t("gatherContext.banner", { count: fresh.length })}
      </Banner>
      {open && (
        <Modal variant="action" aria-labelledby={titleId}>
          <ModalHeader
            title={t("gatherContext.title")}
            titleId={titleId}
            note={
              step === "scan" || step === "confirmPlan"
                ? t("gatherContext.stepScan")
                : step === "done"
                  ? t("gatherContext.stepApply")
                  : t("gatherContext.stepPlan")
            }
            onClose={close}
          />
          <div className="modal__body gather__body">
            {step === "scan" && (
              <>
                <p>{t("gatherContext.scanIntro")}</p>
                <ul className="gather__list">
                  {items.map((item) => (
                    <li
                      key={item.label}
                      className={item.state === "skipped" ? "gather__off" : ""}
                    >
                      <span className="mono">{item.label}</span>
                      <span>
                        {item.state === "skipped"
                          ? t("gatherContext.skipped", { reason: item.reason })
                          : t("gatherContext.size", { count: item.size })}
                      </span>
                    </li>
                  ))}
                </ul>
                <Field label={t("gatherContext.extraSources")} wrap stack>
                  <textarea
                    className="gather__paths mono"
                    rows={3}
                    value={paths}
                    placeholder={t("gatherContext.extraPlaceholder")}
                    onChange={(event) => setPaths(event.target.value)}
                  />
                </Field>
                <div>
                  <Button variant="secondary" size="sm" onClick={saveSources}>
                    {t("gatherContext.readThem")}
                  </Button>
                </div>
              </>
            )}
            {step === "confirmPlan" && estimate && (
              <p>
                {t("gatherContext.confirmPlan", {
                  model: estimate.model,
                  connection: estimate.connection,
                  sources: estimate.sources,
                  tokens: estimate.tokens,
                  calls: estimate.calls,
                })}
              </p>
            )}
            {(step === "planning" || step === "applying") && (
              <p>
                <Spinner label={t(`gatherContext.${step}`)} />{" "}
                {t(`gatherContext.${step}`)}
              </p>
            )}
            {step === "plan" && plan && (
              <>
                <p>{t("gatherContext.planIntro", { file: plan.file })}</p>
                <table className="gather__table">
                  <thead>
                    <tr>
                      <th>{t("gatherContext.action")}</th>
                      <th>{t("gatherContext.target")}</th>
                      <th>{t("gatherContext.source")}</th>
                      <th>{t("gatherContext.reason")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {plan.rows.map((row) => (
                      <tr key={row.source}>
                        <td>{row.action}</td>
                        <td className="mono">{row.target}</td>
                        <td className="mono">{row.source}</td>
                        <td>{row.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p>
                  {estimate && estimate.calls > 0
                    ? t("gatherContext.confirmApply", {
                        targets: estimate.calls,
                        tokens: estimate.tokens,
                      })
                    : t("gatherContext.confirmApplyFree")}
                </p>
              </>
            )}
            {step === "done" && (
              <>
                <p>
                  {Object.entries(counts)
                    .map(([status, count]) =>
                      t("gatherContext.result", { count, status })
                    )
                    .join(", ")}
                  . {t("gatherContext.sourcesUntouched")}
                </p>
                <ul className="gather__list">
                  {results.map((r) => (
                    <li key={r.source}>
                      <span className="mono">{r.target}</span>
                      <span>{r.status}</span>
                      <span className="gather__off">{r.detail}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
          <div className="modal-acts">
            {step === "scan" && (
              <Button onClick={toConfirmPlan}>
                {t("gatherContext.continue")}
              </Button>
            )}
            {step === "confirmPlan" && (
              <>
                <Button variant="secondary" onClick={() => setStep("scan")}>
                  {t("gatherContext.back")}
                </Button>
                <Button onClick={toPlan}>{t("gatherContext.makePlan")}</Button>
              </>
            )}
            {step === "plan" && (
              <>
                <Button variant="secondary" onClick={close}>
                  {t("common:general.cancel")}
                </Button>
                <Button onClick={apply}>{t("gatherContext.apply")}</Button>
              </>
            )}
            {step === "done" && (
              <Button onClick={close}>{t("gatherContext.close")}</Button>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}

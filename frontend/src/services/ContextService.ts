import type {
  ContextEstimate,
  ContextPlan,
  ContextResult,
  ContextScan,
} from "@/globals/ts/types/ResInterfaces";
import {
  applyContextPlan as applyRequest,
  estimateContextApply as estimateApplyRequest,
  estimateContextPlan as estimatePlanRequest,
  fetchContextScan,
  makeContextPlan as planRequest,
  saveContextSources as saveRequest,
} from "@/api/ContextApi";
import i18n from "@/libs/lang/i18n";
import { statusOf } from "@/services/ApiErrorService";
import { OpRes, type OpFail } from "@/utils/enums/ActionOps";
import { showErrorToast } from "@/utils/feedback/ToastUtils";

export { fetchContextScan };

/** A step of gathering the context: its data, or `OpRes.fail` after the toast (409: no model to ask). */
async function step<T>(call: () => Promise<T>): Promise<T | OpFail> {
  try {
    return await call();
  } catch (cause) {
    if (statusOf(cause) === 409) {
      showErrorToast(i18n.t("gather:gatherContext.noModel"));
      return OpRes.fail;
    }
    showErrorToast(
      i18n.t("gather:gatherContext.failed", {
        message: cause instanceof Error ? cause.message : String(cause),
      })
    );
    return OpRes.fail;
  }
}

export const estimateContextPlan = (): Promise<ContextEstimate | OpFail> =>
  step(estimatePlanRequest);

export const makeContextPlan = (): Promise<ContextPlan | OpFail> =>
  step(planRequest);

export const estimateContextApply = (): Promise<ContextEstimate | OpFail> =>
  step(estimateApplyRequest);

export const applyContextPlan = (): Promise<
  { results: ContextResult[] } | OpFail
> => step(applyRequest);

/** Replace the sources the user adds, then scan again: the new scan, or `OpRes.fail`. */
export const saveContextSources = (
  paths: string[]
): Promise<ContextScan | OpFail> =>
  step(async () => {
    await saveRequest(paths);
    return fetchContextScan();
  });

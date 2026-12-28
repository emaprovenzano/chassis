import { useState } from "react";
import type { ApprovalDecision } from "@/globals/ts/types/DataInterfaces";
import { APPROVAL_EXPIRED, resolveApproval } from "@/services/SessionsService";
import { type ApprovalAction } from "@/services/SessionsApprovalsService";
import { OpRes } from "@/utils/enums/ActionOps";

/** Sends the user's decision on an approval and tells the stream it is resolved. */
export function useApprovalDecisions(
  runId: string,
  dispatchApprovals: (action: ApprovalAction) => void
) {
  const [busyApproval, setBusyApproval] = useState<string | null>(null);

  async function decide(
    approvalId: string,
    decision: ApprovalDecision,
    message?: string
  ) {
    setBusyApproval(approvalId);
    const result = await resolveApproval(runId, approvalId, decision, message);
    if (result === OpRes.success) {
      dispatchApprovals({
        type: "resolved",
        approvalId,
        decision,
      } satisfies ApprovalAction);
    } else if (result === APPROVAL_EXPIRED) {
      // The server no longer knows the request (it stopped meanwhile): close the card.
      dispatchApprovals({ type: "expired", approvalId });
    }
    setBusyApproval(null);
  }

  return { busyApproval, decide };
}

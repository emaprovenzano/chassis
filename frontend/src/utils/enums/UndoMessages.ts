import type { UndoErrorCode } from "@/globals/ts/types/DataInterfaces";

export const UNDO_MESSAGES: Record<UndoErrorCode, string> = {
  dirty: "memory:undoMessages.dirty",
  conflict: "memory:undoMessages.conflict",
  already_reverted: "memory:undoMessages.alreadyReverted",
  not_undoable: "memory:undoMessages.notUndoable",
};

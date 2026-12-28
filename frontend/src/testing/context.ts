import type { ContextScan } from "@/globals/ts/types/ResInterfaces";

/** What `/api/context/scan` answers for a project with nothing to gather: a complete shape. */
export const EMPTY_CONTEXT_SCAN: ContextScan = {
  items: [],
  little: false,
  sources: [],
};

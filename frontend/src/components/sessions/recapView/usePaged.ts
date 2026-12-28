import { useState } from "react";

/** How many rows a Recap list shows at a time. */
export const RECAP_PAGE = 12;

/** One page of *items* and the state the matching ``Pager`` needs. */
export function usePaged<T>(items: T[]) {
  const [page, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(items.length / RECAP_PAGE));
  const current = Math.min(page, pages - 1);
  return {
    items: items.slice(current * RECAP_PAGE, (current + 1) * RECAP_PAGE),
    current,
    pages,
    setPage,
  };
}

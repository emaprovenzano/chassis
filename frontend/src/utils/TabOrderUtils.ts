/** Move one item of a list to another place; the list is returned as it was when nothing moves. */
export function moveItem<T>(list: readonly T[], from: number, to: number): T[] {
  if (
    from < 0 ||
    from >= list.length ||
    to < 0 ||
    to >= list.length ||
    from === to
  ) {
    return [...list];
  }
  const next = [...list];
  const [item] = next.splice(from, 1);
  next.splice(to, 0, item);
  return next;
}

/**
 * Where a dragged tab would be dropped: the number of tab centres the pointer has passed. 0 puts it
 * before the first tab, `centres.length` after the last.
 */
export function insertionIndex(
  centres: readonly number[],
  pointerX: number
): number {
  return centres.filter((centre) => centre < pointerX).length;
}

/** The final index of the dragged tab once it is taken out and put at an insertion index. */
export function finalIndex(from: number, insertion: number): number {
  return insertion > from ? insertion - 1 : insertion;
}

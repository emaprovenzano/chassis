const SEEN_KEY = "chassis.memory.extractionSeen";

/** The id of the newest saved note the user has already been shown (0: none). */
export function loadNotesSeen(): number {
  try {
    return Number(window.localStorage.getItem(SEEN_KEY)) || 0;
  } catch {
    return 0;
  }
}

/** Remember that the notes up to `id` were shown; never moves the stamp back. */
export function markNotesSeen(id: number): void {
  if (id <= loadNotesSeen()) return;
  try {
    window.localStorage.setItem(SEEN_KEY, String(id));
  } catch {
    // storage unavailable: the notes show as new again on the next visit
  }
}

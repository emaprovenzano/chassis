/**
 * One navigation line, to the browser console only: a bounce between shell and frame
 * can be read there. It no longer goes to the server log, where it passed for a client error.
 */
export function logNav(who: "shell" | "frame", message: string): void {
  console.debug(`nav ${who}: ${message}`);
}

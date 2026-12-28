/** The browser's local storage, or ``null`` where it is not available (a locked-down webview). */
export function safeStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

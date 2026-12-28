const NAME_CACHE = "chassis.projectName.";

/** The last name the server told us for a project: shown while it is unreachable or loading. */
export function cachedProjectName(id: string | null): string | null {
  try {
    return id ? window.localStorage.getItem(`${NAME_CACHE}${id}`) : null;
  } catch {
    return null;
  }
}

export function rememberProjectName(id: string | null, name: string): void {
  try {
    if (id) {
      window.localStorage.setItem(`${NAME_CACHE}${id}`, name);
    }
  } catch {
    // No storage: the name comes from the server at the next load.
  }
}

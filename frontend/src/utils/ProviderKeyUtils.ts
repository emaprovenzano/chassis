/** A name a shell can hold: letters, digits and underscores, not starting with a digit. */
export function isVariableName(name: string): boolean {
  return /^[A-Za-z_][A-Za-z0-9_]{0,63}$/.test(name.trim());
}

/** Something a user pasted into the name field that is a key, not a name. */
export function looksLikeKey(text: string): boolean {
  const value = text.trim();
  if (!value) {
    return false;
  }
  return value.startsWith("sk-") || (value.length > 40 && !value.includes("_"));
}

/** A branch name made from a pattern, to show what it means while it is typed. */
export function branchPreview(pattern: string): string {
  return pattern
    .replace("{type}", "feat")
    .replace("{ticket}", "S-00042")
    .replace("{slug}", "login-form");
}

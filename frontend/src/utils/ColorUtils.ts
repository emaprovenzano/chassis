/** Whether *value* is a colour the app can store (`#rrggbb`). */
export function isHexColor(value: string): boolean {
  return /^#[0-9a-fA-F]{6}$/.test(value);
}

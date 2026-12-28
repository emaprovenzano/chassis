import { describe, expect, it } from "vitest";

const sources = import.meta.glob<string>(
  ["/src/**/*.{ts,tsx}", "!/src/**/*.test.{ts,tsx}"],
  {
    query: "?raw",
    import: "default",
    eager: true,
  }
);

describe("browser dialogs", () => {
  it("are not used anywhere in src (use ui/ConfirmDialog)", () => {
    expect(Object.keys(sources).length).toBeGreaterThan(10);
    const offenders = Object.entries(sources)
      .filter(([, text]) =>
        /\b(window\.)?(confirm|alert|prompt)\s*\(/.test(text)
      )
      .map(([file]) => file);
    expect(offenders).toEqual([]);
  });
});

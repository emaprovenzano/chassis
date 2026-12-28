import type { ConnectionColors } from "@/contexts/ConnectionColorsContext";

/** Badge color of a connection: its own, else its harness's; unknown ones are neutral. */
export function connectionColor(
  colors: ConnectionColors,
  connection: string | null | undefined,
  harness?: string | null
): string | null {
  return (
    colors[(connection ?? "").toLowerCase()] ??
    colors[(harness ?? "").toLowerCase()] ??
    null
  );
}

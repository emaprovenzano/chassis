import "./InfoRows.scss";
import type { ReactNode } from "react";

export interface InfoRow {
  label: string;
  value: ReactNode;
  /** The value is code (a path, an address, a version): monospace. */
  mono?: boolean;
}

/** Read-only facts as label / value rows: a definition list that runs edge to edge in a `Card flush`. */
export default function InfoRows({ rows }: { rows: InfoRow[] }) {
  return (
    <dl className="info-rows">
      {rows.map((row) => (
        <div className="info-rows__row" key={row.label}>
          <dt>{row.label}</dt>
          <dd className={row.mono ? "mono" : undefined}>{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}

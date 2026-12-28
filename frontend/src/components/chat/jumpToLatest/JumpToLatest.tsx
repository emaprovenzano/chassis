import "./JumpToLatest.scss";
import type { ReactNode } from "react";
import { ArrowDown } from "@phosphor-icons/react";

/** The floating button that scrolls a thread back to its end. */
export default function JumpToLatest({
  onClick,
  children,
}: {
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button type="button" className="jump-to-latest" onClick={onClick}>
      <ArrowDown className="ic" aria-hidden="true" />
      {children}
    </button>
  );
}

import { Info } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import IconButton from "@/components/ui/iconButton/IconButton";
import Tooltip from "@/components/ui/tooltip/Tooltip";

interface InfoTipProps {
  /** The accessible name of the "i" button. */
  label: string;
  /** What the tooltip explains. */
  children: ReactNode;
}

/** An "i" icon next to a field; hover or focus shows the explanation. */
export default function InfoTip({ label, children }: InfoTipProps) {
  return (
    <Tooltip content={children} align="end" side="bottom">
      <IconButton aria-label={label}>
        <Info className="ic" aria-hidden="true" />
      </IconButton>
    </Tooltip>
  );
}

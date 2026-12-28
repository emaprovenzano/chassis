import "./Resizer.scss";
import type { PointerEvent as ReactPointerEvent } from "react";
import { clamp } from "@/utils/NumberUtils";

interface ResizerProps {
  width: number;
  min: number;
  max: number;
  /** True when dragging left should grow the panel (panel on the right). */
  invert?: boolean;
  label: string;
  onChange: (width: number) => void;
}

export default function Resizer({
  width,
  min,
  max,
  invert = false,
  label,
  onChange,
}: ResizerProps) {
  function handlePointerDown(event: ReactPointerEvent<HTMLDivElement>) {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = width;
    // Widths are design pixels (16 px = 1rem); the pointer moves in screen pixels.
    const scale =
      Number.parseFloat(getComputedStyle(document.documentElement).fontSize) /
        16 || 1;
    document.body.classList.add("is-resizing");

    function handlePointerMove(moveEvent: PointerEvent) {
      const delta = invert
        ? startX - moveEvent.clientX
        : moveEvent.clientX - startX;
      onChange(clamp(startWidth + delta / scale, min, max));
    }

    function handlePointerUp() {
      document.body.classList.remove("is-resizing");
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
    }

    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", handlePointerUp);
  }

  return (
    <div
      className="resizer"
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      onPointerDown={handlePointerDown}
    />
  );
}

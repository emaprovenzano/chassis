/**
 * Where a floating menu goes: below its trigger when it fits, above when it does not, and clamped
 * inside the viewport. Pure and testable, so the flip/clamp rules live in one place instead of in
 * each menu (item 6).
 */

export interface Anchor {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

export interface Size {
  width: number;
  height: number;
}

export interface Placement {
  left: number;
  top: number;
  /** The height the menu may use before it has to scroll. */
  maxHeight: number;
  flippedX: boolean;
  flippedY: boolean;
}

export interface PlaceOptions {
  /** Space between the trigger and the menu. */
  gap?: number;
  /** Room kept between the menu and the edge of the viewport. */
  margin?: number;
}

export function placeMenu(
  anchor: Anchor,
  size: Size,
  viewport: Size,
  { gap = 4, margin = 8 }: PlaceOptions = {}
): Placement {
  const roomBelow = viewport.height - anchor.bottom - gap - margin;
  const roomAbove = anchor.top - gap - margin;
  const flippedY = size.height > roomBelow && roomAbove > roomBelow;
  const top = flippedY ? anchor.top - gap - size.height : anchor.bottom + gap;
  const maxHeight = Math.max(
    0,
    Math.min(size.height, flippedY ? roomAbove : roomBelow)
  );

  const flippedX = anchor.left + size.width > viewport.width - margin;
  const left = flippedX ? anchor.right - size.width : anchor.left;

  return {
    left: Math.max(
      margin,
      Math.min(left, viewport.width - margin - size.width)
    ),
    top: Math.max(margin, Math.min(top, viewport.height - margin - maxHeight)),
    maxHeight,
    flippedX,
    flippedY,
  };
}

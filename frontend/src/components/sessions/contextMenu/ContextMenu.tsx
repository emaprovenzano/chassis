import type {
  ContextMenuAction,
  ContextMenuItem,
} from "@/services/ContextMenuItemsService";
import { Fragment } from "react";
import Menu, { MenuItem, MenuSeparator } from "@/components/ui/menu/Menu";

interface ContextMenuProps {
  items: ContextMenuItem[];
  x: number;
  y: number;
  label: string;
  onAction: (action: ContextMenuAction) => void;
  onClose: () => void;
  /** Clicks on this element do not count as outside clicks (the toggle button). */
  trigger?: HTMLElement | null;
}

/** A menu that opens at a point (a right click, the "…" button): `Menu` with a zero-size anchor. */
export default function ContextMenu({
  items,
  x,
  y,
  label,
  onAction,
  onClose,
  trigger,
}: ContextMenuProps) {
  return (
    <Menu
      anchor={{ left: x, top: y, right: x, bottom: y }}
      trigger={trigger}
      label={label}
      onClose={onClose}
    >
      {items.map((item, index) => (
        <Fragment key={item.action}>
          {/* what destroys data sits apart, at the end */}
          {item.danger && index > 0 && !items[index - 1].danger && (
            <MenuSeparator />
          )}
          <MenuItem danger={item.danger} onClick={() => onAction(item.action)}>
            {item.label}
          </MenuItem>
        </Fragment>
      ))}
    </Menu>
  );
}

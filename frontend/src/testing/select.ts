import { fireEvent, screen, within } from "@testing-library/react";

/**
 * Helpers to drive `ui/Select` in jsdom tests. A native `<select>` was a
 * value in the DOM; this one is a trigger plus a panel in a body portal, so a test opens it by the
 * control's accessible name and picks the option by its text.
 */

/**
 * The trigger of the Select named `label`. A page can have another button with the same name (the
 * memory "Push" select and the "Push" button, for one), so the trigger is the one that opens a list.
 */
export function selectTrigger(label: string): HTMLButtonElement {
  const found = screen
    .getAllByRole("button", { name: label })
    .filter((element) => element.getAttribute("aria-haspopup") === "listbox");
  if (found.length !== 1) {
    throw new Error(
      `expected one select named ${label}, found ${found.length}`
    );
  }
  return found[0] as HTMLButtonElement;
}

/** Open the Select named `label` and pick the option whose text matches `option`. */
export function pickOption(label: string, option: string | RegExp): void {
  fireEvent.click(selectTrigger(label));
  const panel = screen.getByRole("listbox", { name: label });
  fireEvent.click(within(panel).getByRole("option", { name: option }));
}

/** The text the trigger shows, i.e. the label of the chosen option. */
export function selectText(label: string): string {
  return selectTrigger(label).textContent?.trim() ?? "";
}

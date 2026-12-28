import type { RenderOptions } from "@testing-library/react";
import type { ReactElement } from "react";
import { render as renderWithRtl } from "@testing-library/react";
import { withStore } from "@/testing/withStore";

/** `render` for a component that reads the store of this document. */
export function render(
  ui: ReactElement,
  options?: Omit<RenderOptions, "queries">
) {
  return renderWithRtl(ui, { wrapper: withStore, ...options });
}

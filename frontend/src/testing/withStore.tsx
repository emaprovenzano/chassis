import type { ReactNode } from "react";
import { Provider } from "react-redux";
import { store } from "@/redux/config/store";

/** `renderHook(..., { wrapper: withStore })`: the hooks read the store of this document. */
export function withStore({ children }: { children: ReactNode }) {
  return <Provider store={store}>{children}</Provider>;
}

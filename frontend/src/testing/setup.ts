import { cleanup } from "@testing-library/react";
import { afterEach, expect } from "vitest";
import i18n from "@/libs/lang/i18n";
import { resetState, store } from "@/redux/config/store";

// A text that has no entry would show its key: fail the test that rendered it.
const missing: string[] = [];
i18n.options.saveMissing = true;
i18n.options.missingKeyHandler = (_languages, namespace, key) => {
  missing.push(`${namespace}:${key}`);
};

// jsdom has no matchMedia: the theme (read at the app root) asks the system for its preference.
if (typeof window !== "undefined") {
  window.matchMedia ??= ((query: string) => ({
    matches: false,
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  })) as unknown as typeof window.matchMedia;
}

afterEach(() => {
  cleanup(); // unmount first: a mounted hook holds its feed
  store.dispatch(resetState());
  expect(missing.splice(0)).toEqual([]);
});

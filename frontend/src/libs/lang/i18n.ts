import i18n, { type Resource } from "i18next";
import { initReactI18next } from "react-i18next";
import {
  detectLanguage,
  FALLBACK_LANGUAGE,
  LANGUAGE_STORAGE_KEY,
} from "./languages";

// One folder per language, one JSON file per namespace: `<lng>/<namespace>.json`.
const files = import.meta.glob<Record<string, unknown>>("./*/*.json", {
  eager: true,
  import: "default",
});

const resources: Resource = {};
const namespaces = new Set<string>();
for (const [path, content] of Object.entries(files)) {
  const [, language, namespace] = path.match(/^\.\/([^/]+)\/([^/]+)\.json$/)!;
  (resources[language] ??= {})[namespace] = content;
  namespaces.add(namespace);
}

void i18n.use(initReactI18next).init({
  resources,
  lng: detectLanguage(),
  fallbackLng: FALLBACK_LANGUAGE,
  defaultNS: "common",
  ns: [...namespaces],
  interpolation: { escapeValue: false },
});

i18n.on("languageChanged", (language) => {
  if (typeof document !== "undefined") {
    document.documentElement.lang = language;
  }
});

if (typeof document !== "undefined") {
  document.documentElement.lang = i18n.language;
}

/** Switch the interface language and remember the choice in this browser. */
export function setLanguage(language: string): Promise<unknown> {
  try {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, language);
  } catch {
    // The choice then lasts until the page reloads.
  }
  return i18n.changeLanguage(language);
}

export default i18n;

export interface Language {
  /** The folder name under `libs/lang/` and the value of the `language` app setting. */
  code: string;
  /** The language's own name, shown in the language selects. */
  name: string;
}

/** The one list of interface languages: adding one is a folder of JSON files plus an entry here. */
export const LANGUAGES: Language[] = [
  { code: "en", name: "English" },
  { code: "it", name: "Italiano" },
];

export const FALLBACK_LANGUAGE = "en";

/** Where the browser keeps the last choice; the app setting in `config.toml` wins when it has one. */
export const LANGUAGE_STORAGE_KEY = "chassis.lang";

export function isSupportedLanguage(code: string | null | undefined): boolean {
  return LANGUAGES.some((language) => language.code === code);
}

/** The language this browser last used, if any (and if it is still supported). */
export function storedLanguage(): string | null {
  try {
    const saved = window.localStorage.getItem(LANGUAGE_STORAGE_KEY);
    return isSupportedLanguage(saved) ? saved : null;
  } catch {
    return null;
  }
}

/** Saved choice, then the browser language, then English. */
export function detectLanguage(): string {
  const saved = storedLanguage();
  if (saved) {
    return saved;
  }
  const browser =
    typeof navigator !== "undefined"
      ? navigator.language?.toLowerCase().split("-")[0]
      : undefined;
  return isSupportedLanguage(browser) ? (browser as string) : FALLBACK_LANGUAGE;
}

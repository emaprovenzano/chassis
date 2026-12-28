// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import GeneralSection from "@/components/settings/generalSection/GeneralSection";
import StatusPill from "@/components/sessions/statusPill/StatusPill";
import { pickOption } from "@/testing/select";
import { eyebrowParts } from "@/utils/EyebrowUtils";
import i18n, { setLanguage } from "./i18n";
import { LANGUAGES } from "./languages";

type Json = { [key: string]: Json | string };

const FILES = import.meta.glob<Json>("./*/*.json", {
  eager: true,
  import: "default",
});
const SOURCES = import.meta.glob<string>(
  ["/src/**/*.ts", "/src/**/*.tsx", "!/src/**/*.test.*", "!/src/libs/lang/**"],
  { query: "?raw", import: "default", eager: true }
);

/** `<lng>` → `<namespace>` → flat `group.key` → text. */
function load(): Record<string, Record<string, Record<string, string>>> {
  const flat = (node: Json, prefix = ""): Record<string, string> =>
    Object.entries(node).reduce<Record<string, string>>(
      (out, [key, value]) =>
        typeof value === "string"
          ? { ...out, [prefix + key]: value }
          : { ...out, ...flat(value, `${prefix}${key}.`) },
      {}
    );
  const result: Record<string, Record<string, Record<string, string>>> = {};
  for (const [path, content] of Object.entries(FILES)) {
    const [, lng, ns] = path.match(/^\.\/([^/]+)\/([^/]+)\.json$/)!;
    (result[lng] ??= {})[ns] = flat(content);
  }
  return result;
}

const placeholders = (text: string) =>
  (text.match(/\{\{\w+\}\}/g) ?? []).sort().join();

afterEach(() => {
  cleanup();
  act(() => void setLanguage("en"));
  window.localStorage.clear();
});

describe("language files", () => {
  const resources = load();

  it("has a folder for every supported language and nothing else", () => {
    expect(Object.keys(resources).sort()).toEqual(
      LANGUAGES.map((language) => language.code).sort()
    );
  });

  it("gives every language the same namespaces and keys as English", () => {
    const problems: string[] = [];
    for (const [lng, namespaces] of Object.entries(resources)) {
      expect(Object.keys(namespaces).sort()).toEqual(
        Object.keys(resources.en).sort()
      );
      for (const [ns, texts] of Object.entries(resources.en)) {
        const other = namespaces[ns] ?? {};
        for (const key of Object.keys(texts)) {
          if (!(key in other)) {
            problems.push(`${lng}/${ns}: missing ${key}`);
          }
        }
        for (const key of Object.keys(other)) {
          if (!(key in texts)) {
            problems.push(`${lng}/${ns}: extra ${key}`);
          }
        }
      }
    }
    expect(problems).toEqual([]);
  });

  it("has the engine-start recap in both languages", () => {
    expect(resources.en.common["errors.engine_start_failed"]).toBe(
      "{{connection}} did not start. Try again; details in the log."
    );
    expect(resources.it.common["errors.engine_start_failed"]).toBe(
      "{{connection}} non è partito. Riprova; i dettagli sono nel log."
    );
  });

  it("has no empty text and the same placeholders in every language", () => {
    const problems: string[] = [];
    for (const [lng, namespaces] of Object.entries(resources)) {
      for (const [ns, texts] of Object.entries(namespaces)) {
        for (const [key, text] of Object.entries(texts)) {
          if (text.trim() === "") {
            problems.push(`${lng}/${ns}: ${key} is empty`);
          } else if (
            placeholders(text) !== placeholders(resources.en[ns]?.[key] ?? text)
          ) {
            problems.push(`${lng}/${ns}: ${key} has other placeholders`);
          }
        }
      }
    }
    expect(problems).toEqual([]);
  });

  it("has an English text for every key used in the sources", () => {
    expect(Object.keys(SOURCES).length).toBeGreaterThan(50);
    const english = resources.en;
    const exists = (ns: string, key: string) =>
      key in (english[ns] ?? {}) ||
      `${key}_one` in (english[ns] ?? {}) ||
      `${key}_other` in (english[ns] ?? {});
    const missing: string[] = [];
    for (const [file, text] of Object.entries(SOURCES)) {
      const fileNs = text.match(/useTranslation\("(\w+)"\)/)?.[1] ?? "common";
      // t("key"), i18n.t("ns:key") and the "ns:key" strings of the label tables.
      const keys = [
        ...[...text.matchAll(/\bt\(\s*"([\w.:]+)"/g)].map((match) => match[1]),
        ...[...text.matchAll(/"(\w+:\w+\.[\w.]+)"/g)].map((match) => match[1]),
      ];
      for (const key of keys) {
        const [ns, id] = key.includes(":") ? key.split(":") : [fileNs, key];
        if (!exists(ns, id)) {
          missing.push(`${file}: ${key}`);
        }
      }
    }
    expect([...new Set(missing)]).toEqual([]);
  });
});

describe("translate", () => {
  it("shows English by default and fills placeholders", () => {
    expect(i18n.t("common:general.cancel")).toBe("Cancel");
    expect(eyebrowParts("chassis", "main", 2).at(-1)).toBe(
      "2 sessions need you"
    );
  });

  it("switches components and pure helpers to Italian without a reload", () => {
    render(<StatusPill status="running" />);
    expect(screen.getByText("Running")).toBeTruthy();
    act(() => void setLanguage("it"));
    expect(screen.getByText("In corso")).toBeTruthy();
    expect(eyebrowParts("chassis", "main", 2).at(-1)).toBe(
      "2 sessioni ti aspettano"
    );
    cleanup();
    render(
      <ConfirmDialog
        title="Confirm"
        onConfirm={() => undefined}
        onCancel={() => undefined}
      />
    );
    expect(screen.getByRole("button", { name: "Annulla" })).toBeTruthy();
  });

  it("uses the plural forms of the language", () => {
    expect(i18n.t("chat:contextReadout.turn", { count: 1 })).toBe("1 turn");
    expect(i18n.t("chat:contextReadout.turn", { count: 2 })).toBe("2 turns");
    act(() => void setLanguage("it"));
    expect(i18n.t("chat:contextReadout.turn", { count: 1 })).toBe("1 turno");
    expect(i18n.t("chat:contextReadout.turn", { count: 3 })).toBe("3 turni");
  });

  it("remembers the choice in this browser", () => {
    act(() => void setLanguage("it"));
    expect(window.localStorage.getItem("chassis.lang")).toBe("it");
  });
});

describe("adding a language", () => {
  it("lists a language added to the supported list in the language select", () => {
    LANGUAGES.push({ code: "xx", name: "Xxish" });
    i18n.addResourceBundle("xx", "common", {
      general: { language: "Lingua XX" },
    });
    try {
      render(<GeneralSection theme="light" userName="Ada" />);
      pickOption("Language", "Xxish");
      fireEvent.click(screen.getByRole("button", { name: "Save" }));
      expect(i18n.language).toBe("xx");
      expect(screen.getByText("Lingua XX")).toBeTruthy();
    } finally {
      LANGUAGES.pop();
      i18n.removeResourceBundle("xx", "common");
    }
  });
});

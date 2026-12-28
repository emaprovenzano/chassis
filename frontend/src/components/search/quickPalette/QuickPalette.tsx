import "./QuickPalette.scss";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { createPortal } from "react-dom";
import {
  MagnifyingGlass,
  TerminalWindow,
  Brain,
  File,
  Stack,
} from "@phosphor-icons/react";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import StatusPill from "@/components/sessions/statusPill/StatusPill";
import { buildRunSource } from "@/services/SearchPaletteService";
import {
  searchSources,
  type PaletteGroup,
  type PaletteItem,
  type PaletteSource,
} from "@/utils/PaletteUtils";
import { loadRecents } from "@/services/RecentsService";
import { useTranslation } from "react-i18next";
import SectionLabel from "@/components/ui/sectionLabel/SectionLabel";
import i18n from "@/libs/lang/i18n";

const DEBOUNCE_MS = 150;
const RECENT_LIMIT = 3;

/** Most recently opened items per group (runs, files + memory), newest first. */
function recentGroups(
  sources: PaletteSource[],
  recents: string[]
): PaletteGroup[] {
  const byKey = new Map<string, PaletteItem>();
  for (const source of sources) {
    for (const item of source.items) {
      if (item.recentKey) {
        byKey.set(item.recentKey, item);
      }
    }
  }
  const pick = (prefixes: string[]) =>
    recents
      .filter((key) => prefixes.some((prefix) => key.startsWith(prefix)))
      .map((key) => byKey.get(key))
      .filter((item): item is PaletteItem => item !== undefined)
      .slice(0, RECENT_LIMIT);
  return [
    {
      source: {
        id: "recent-runs",
        label: i18n.t("search:quickPalette.recentSessions"),
        items: [],
      },
      items: pick(["run:"]),
    },
    {
      source: {
        id: "recent-files",
        label: i18n.t("search:quickPalette.recentFiles"),
        items: [],
      },
      items: pick(["file:", "memory:"]),
    },
  ].filter((group) => group.items.length > 0);
}

interface QuickPaletteProps {
  runs: RunSummary[];
  /** Additional sources (Files, Memory) merged after Runs. */
  extraSources?: PaletteSource[];
  onOpenRun: (runId: string) => void;
  onClose: () => void;
}

function KindIcon({ source }: { source: string }) {
  const Icon =
    source === "files"
      ? File
      : source === "memory"
        ? Brain
        : source === "projects"
          ? Stack
          : TerminalWindow;
  return (
    <span className="pi-kind">
      <Icon className="ic" aria-hidden="true" />
    </span>
  );
}

export default function QuickPalette({
  runs,
  extraSources = [],
  onOpenRun,
  onClose,
}: QuickPaletteProps) {
  const { t } = useTranslation("search");
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [active, setActive] = useState(0);
  const [recents] = useState(loadRecents);
  const inputRef = useRef<HTMLInputElement>(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    function handleEscape(event: globalThis.KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
      }
    }
    document.addEventListener("keydown", handleEscape);
    return () => document.removeEventListener("keydown", handleEscape);
  }, []);

  const sources = useMemo(
    () => [buildRunSource(runs), ...extraSources],
    [runs, extraSources]
  );
  useEffect(() => {
    const timer = window.setTimeout(
      () => {
        setDebouncedQuery(query.trim() ? query : "");
        setActive(0);
      },
      query.trim() ? DEBOUNCE_MS : 0
    );
    return () => window.clearTimeout(timer);
  }, [query]);

  const searching = debouncedQuery.trim().length > 0;
  const groups = useMemo(
    () =>
      searching
        ? searchSources(sources, debouncedQuery)
        : recentGroups(sources, recents),
    [sources, debouncedQuery, searching, recents]
  );
  const items = useMemo(() => groups.flatMap((group) => group.items), [groups]);
  const activeId = items[active] ? `palette-item-${active}` : undefined;

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    document
      .getElementById(`palette-item-${active}`)
      ?.scrollIntoView?.({ block: "nearest" });
  }, [active]);

  function openItem(item: PaletteItem | undefined) {
    if (!item) {
      return;
    }
    if (item.runId) {
      onOpenRun(item.runId);
    }
    item.onOpen?.();
    onClose();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((index) =>
        items.length === 0 ? 0 : (index + 1) % items.length
      );
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((index) =>
        items.length === 0 ? 0 : (index - 1 + items.length) % items.length
      );
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      openItem(items[active]);
    }
  }

  return createPortal(
    <div
      className="palette-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        className="palette"
        role="dialog"
        aria-modal="true"
        aria-label={t("quickPalette.quickSearch")}
      >
        <header className="palette-head">
          <MagnifyingGlass className="ic" aria-hidden="true" />
          <input
            ref={inputRef}
            className="palette-input"
            type="text"
            role="combobox"
            aria-label={t("quickPalette.searchRuns")}
            aria-expanded="true"
            aria-controls="palette-results"
            aria-autocomplete="list"
            aria-activedescendant={activeId}
            placeholder={t("common:general.searchFilesMemoryChats")}
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
            }}
            onKeyDown={handleKeyDown}
          />
          <kbd>esc</kbd>
        </header>
        <div
          id="palette-results"
          className="palette-body"
          role="listbox"
          aria-label={t("quickPalette.results")}
          hidden={groups.length === 0 && !searching}
        >
          {groups.length === 0 && searching && (
            <p className="palette-empty">{t("quickPalette.noMatches")}</p>
          )}
          {groups.map((group) => (
            <div key={group.source.id}>
              <SectionLabel className="palette-group">
                <span>{group.source.label}</span>
              </SectionLabel>
              {group.items.map((item) => {
                const index = items.indexOf(item);
                return (
                  <button
                    key={`${group.source.id}-${item.id}`}
                    id={`palette-item-${index}`}
                    type="button"
                    role="option"
                    aria-selected={index === active}
                    className={`palette-item${index === active ? " on" : ""}`}
                    onMouseEnter={() => setActive(index)}
                    onClick={() => openItem(item)}
                  >
                    <KindIcon source={group.source.id} />
                    <span className="pi-title mono">{item.title}</span>
                    {item.subtitle && (
                      <span className="pi-sub">{item.subtitle}</span>
                    )}
                    {item.status && <StatusPill status={item.status} />}
                  </button>
                );
              })}
            </div>
          ))}
        </div>
        <footer className="palette-foot" aria-hidden="true">
          <span>
            <kbd>↑</kbd> <kbd>↓</kbd> {t("quickPalette.move")}
          </span>
          <span>
            <kbd>Enter</kbd> {t("quickPalette.open")}
          </span>
          <span>
            <kbd>Esc</kbd> {t("quickPalette.close")}
          </span>
        </footer>
      </div>
    </div>,
    document.body
  );
}

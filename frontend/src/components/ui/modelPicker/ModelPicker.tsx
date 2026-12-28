import { Fragment, useMemo, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { modelShownName } from "@/utils/ModelNameUtils";
import "./ModelPicker.scss";
import Button from "@/components/ui/button/Button";
import Select, { type SelectOption } from "@/components/ui/select/Select";

interface ModelPickerBaseProps {
  /** The section each model is filed under ("OpenCode Go"), shown as a heading. */
  sections?: Record<string, string>;
  /** Accessible name of the picker. */
  label?: string;
  /** Shown in place of the list when the connection offers nothing. */
  empty?: string;
}

/** The checklist of one connection's models (Settings › Provider, the add-provider wizard). */
export interface ModelPickerChecklistProps extends ModelPickerBaseProps {
  variant?: "checklist";
  /** Every model the connection offers: the user never types one. */
  models: string[];
  /** The checked models. */
  selected: string[];
  onChange: (next: string[]) => void;
  /** Display names by model id; a model without one shows its id without the `provider/` prefix. */
  labels?: Record<string, string>;
  /** Saved models the agent no longer offers: listed unchecked and off until the next save. */
  unavailable?: string[];
  /** More models than this: the search field appears. */
  searchAfter?: number;
}

/** One model out of a list (new session, composer, onboarding, a default model). */
export interface ModelPickerSingleProps extends ModelPickerBaseProps {
  variant: "single";
  /** The rows, in the order to show them: the agent's own order, never re-sorted here. */
  options: SelectOption[];
  value: string;
  onChange: (value: string) => void;
  /** Shown, muted, while no model is selected (a model that is no longer offered). */
  placeholder?: string;
  size?: "md" | "sm";
  disabled?: boolean;
  title?: string;
  className?: string;
  icon?: ReactNode;
}

export type ModelPickerProps =
  ModelPickerChecklistProps | ModelPickerSingleProps;

const DEFAULT_SEARCH_AFTER = 10;

/**
 * The models of one connection, in one place: a checklist for the surfaces
 * that save a list, one dropdown for the surfaces that pick a model. Both show the agent's own
 * sections as sticky headings, one per section, in the order the backend gives: the picker never
 * re-sorts models.
 *
 * Checklist: a search field once the list is long, "select all" and "none" that act on the rows
 * currently shown, a counter of the selection, and a list that scrolls inside the modal body
 * instead of making the modal taller.
 */
export default function ModelPicker(props: ModelPickerProps) {
  if (props.variant === "single") {
    const { options, value, onChange, label, placeholder, ...rest } = props;
    return (
      <Select
        label={label ?? ""}
        value={value}
        options={options}
        onChange={onChange}
        placeholder={placeholder}
        size={rest.size}
        disabled={rest.disabled}
        title={rest.title}
        className={rest.className}
        icon={rest.icon}
      />
    );
  }
  return <ModelChecklist {...props} />;
}

/** The checklist half: one row per model, each section a sticky heading. */
function ModelChecklist({
  models,
  selected,
  onChange,
  labels,
  sections,
  label,
  empty,
  unavailable = [],
  searchAfter = DEFAULT_SEARCH_AFTER,
}: ModelPickerChecklistProps) {
  const { t } = useTranslation("common");
  const [query, setQuery] = useState("");
  const checked = useMemo(() => new Set(selected), [selected]);
  // What was checked when the picker opened goes first when the agent names no sections. The
  // order is fixed from then on, so a row does not jump away from under the pointer when ticked
  // With sections the rows keep the agent's order instead.
  const [openedWith] = useState(() => new Set(selected));
  const hasSections = useMemo(
    () => models.some((model) => Boolean(sections?.[model]?.trim())),
    [models, sections]
  );
  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const matching = needle
      ? models.filter((model) =>
          modelShownName(model, labels).toLowerCase().includes(needle)
        )
      : models;
    if (hasSections) {
      return matching;
    }
    return [
      ...matching.filter((model) => openedWith.has(model)),
      ...matching.filter((model) => !openedWith.has(model)),
    ];
  }, [models, query, labels, openedWith, hasSections]);

  // Checked but no longer reported by the connection (an old alias): shown, never dropped silently.
  const gone = useMemo(
    () => selected.filter((model) => !models.includes(model)),
    [selected, models]
  );
  /**
   * The shown rows in their agent's sections, in the order given: one heading per section, even
   * when the agent's list comes back interleaved.
   */
  const grouped = useMemo(
    () => groupBySection(shown, sections),
    [shown, sections]
  );

  function toggle(model: string, on: boolean) {
    onChange(
      on ? [...selected, model] : selected.filter((item) => item !== model)
    );
  }

  /** "Select all" and "None" act on the filtered rows, in the order of the connection's list. */
  function setShown(on: boolean) {
    const visible = new Set(shown);
    if (!on) {
      onChange(selected.filter((model) => !visible.has(model)));
      return;
    }
    const next = [...selected];
    for (const model of shown) {
      if (!next.includes(model)) {
        next.push(model);
      }
    }
    onChange(next);
  }

  return (
    <div className="mp" role="group" aria-label={label ?? t("general.models")}>
      <div className="mp__bar">
        {models.length > searchAfter && (
          <input
            type="search"
            className="mp__search"
            aria-label={t("modelPicker.searchModels")}
            placeholder={t("modelPicker.searchModels")}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        )}
        <Button
          size="sm"
          disabled={shown.length === 0}
          onClick={() => setShown(true)}
        >
          {t("modelPicker.selectAll")}
        </Button>
        <Button
          size="sm"
          disabled={shown.length === 0}
          onClick={() => setShown(false)}
        >
          {t("modelPicker.none")}
        </Button>
        <span className="mp__count" aria-live="polite">
          {t("modelPicker.selected", { n: selected.length })}
        </span>
      </div>
      {models.length === 0 && gone.length === 0 && unavailable.length === 0 ? (
        <p className="mp__empty">
          {empty ?? t("modelPicker.thisConnectionListsNo")}
        </p>
      ) : shown.length === 0 && models.length > 0 ? (
        <p className="mp__empty">{t("modelPicker.noModelMatchesThe")}</p>
      ) : (
        <ul className="mp__list">
          {gone.map((model) => (
            <li key={model}>
              <label className="mp__item">
                <input
                  type="checkbox"
                  checked
                  onChange={(event) => toggle(model, event.target.checked)}
                />
                <span className="mp__name mono" title={model}>
                  {modelShownName(model, labels)}
                </span>
                <span className="mp__gone">
                  {t("modelPicker.notAvailable")}
                </span>
              </label>
            </li>
          ))}
          {unavailable.map((model) => (
            <li key={model}>
              <label className="mp__item mp__item--off">
                <input type="checkbox" checked={false} disabled readOnly />
                <span className="mp__name mono" title={model}>
                  {modelShownName(model, labels)}
                </span>
                <span className="mp__gone">
                  {t("modelPicker.notAvailable")}
                </span>
              </label>
            </li>
          ))}
          {grouped.map((group, index) => (
            <Fragment key={`g${index}`}>
              {group.name && (
                <li className="mp__group" role="presentation">
                  <span aria-hidden="true">{group.name}</span>
                </li>
              )}
              {group.items.map((model) => (
                <li key={model}>
                  <label className="mp__item">
                    <input
                      type="checkbox"
                      checked={checked.has(model)}
                      onChange={(event) => toggle(model, event.target.checked)}
                    />
                    <span className="mp__name mono" title={model}>
                      {modelShownName(model, labels)}
                    </span>
                  </label>
                </li>
              ))}
            </Fragment>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Consecutive models with no section stay as they are; a named section is listed once. */
function groupBySection(
  models: string[],
  sections: Record<string, string> | undefined
): { name: string | null; items: string[] }[] {
  const found: { name: string | null; items: string[] }[] = [];
  const byName = new Map<string, { name: string | null; items: string[] }>();
  for (const model of models) {
    const name = sections?.[model]?.trim() || null;
    if (name === null) {
      found.push({ name, items: [model] });
      continue;
    }
    const known = byName.get(name);
    if (known) {
      known.items.push(model);
      continue;
    }
    const group = { name, items: [model] };
    byName.set(name, group);
    found.push(group);
  }
  return found;
}

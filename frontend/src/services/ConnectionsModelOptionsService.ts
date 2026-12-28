import i18n from "@/libs/lang/i18n";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import type { SelectOption } from "@/components/ui/select/Select";
import { modelShownName } from "@/utils/ModelNameUtils";

export interface ModelOption {
  value: string;
  label: string;
}

/**
 * The models a session can start on: the enabled ones the agent still offers, else everything it
 * offers now, in the agent's own order. A model the agent stopped listing is never
 * proposed; a connection whose agent was never asked keeps its own list.
 */
export function offeredModels(connection: ConnectionInfo): string[] {
  const offered = connection.offered_models;
  if (offered === undefined || offered === null) {
    return connection.models;
  }
  const kept = offered.filter((model) => connection.models.includes(model));
  return kept.length > 0 ? kept : offered;
}

/**
 * The model rows of one connection for a picker: each model's own name, filed under the section
 * its agent gives it. *models* picks a subset (the checked models, a default); without it, the
 * models the agent offers now.
 */
export function modelPickerOptions(
  connection: ConnectionInfo | undefined,
  models?: string[]
): SelectOption[] {
  if (!connection) {
    return [];
  }
  return (models ?? offeredModels(connection)).map((model) => ({
    value: model,
    label: modelShownName(model, connection.model_labels),
    group: connection.model_sections?.[model],
  }));
}

/** ``connection|model`` options of every available connection.
 *
 * An ACP agent with no model list gets one empty-model option: the agent keeps its own default.
 */
export function buildModelOptions(
  connections: ConnectionInfo[]
): ModelOption[] {
  return connections
    .filter((connection) => connection.available)
    .flatMap((connection) => {
      const models = offeredModels(connection);
      return models.length > 0
        ? models.map((model) => ({
            value: `${connection.id}|${model}`,
            label: `${connection.label} · ${modelShownName(model, connection.model_labels)}`,
          }))
        : [
            {
              value: `${connection.id}|`,
              label: `${connection.label} · ${i18n.t("settings:connectionsModelOptions.theHarnessDecides")}`,
            },
          ];
    });
}

/**
 * The model dropdown of one connection: a flat list of its options, each named as the model (the
 * provider's own name, else the id without its `provider/` prefix). *emptyLabel* names the entry of
 * an agent that lists no model.
 */
export function connectionModelSelect(
  options: ModelOption[],
  connection: ConnectionInfo | undefined,
  emptyLabel: string
): { options: SelectOption[] } {
  return {
    options: options.flatMap((option) => {
      const parts = splitModel(option.value);
      if (!connection || parts?.connection !== connection.id) {
        return [];
      }
      return [
        {
          value: option.value,
          label: parts.model
            ? modelShownName(parts.model, connection.model_labels)
            : emptyLabel,
          // The section its agent files it under ("OpenCode Go"), when it names one.
          group: parts.model
            ? connection.model_sections?.[parts.model]
            : undefined,
        },
      ];
    }),
  };
}

/** The model a new session on *connection* starts from: the user's default if enabled, else the first. */
export function startModel(connection: ConnectionInfo): string {
  const models = offeredModels(connection);
  const preferred = connection.default_model;
  return preferred && models.includes(preferred)
    ? preferred
    : (models[0] ?? "");
}

/**
 * The model of the first available connection, as ``connection|model``: what the form starts from when
 * nothing was remembered.
 */
export function firstChoice(connections: ConnectionInfo[]): string {
  const connection = connections.find((item) => item.available);
  if (!connection) {
    return "";
  }
  return `${connection.id}|${startModel(connection)}`;
}

/** Explicit override if still offered, else the preferred value if offered, else the first. */
export function pickModel(
  options: ModelOption[],
  override: string | null,
  preferred: string
): string {
  if (override && options.some((option) => option.value === override)) {
    return override;
  }
  if (options.some((option) => option.value === preferred)) {
    return preferred;
  }
  return options[0]?.value ?? "";
}

/** ``connection`` and ``model`` of a ``connection|model`` value. */
export function splitModel(
  value: string
): { connection: string; model: string } | null {
  const [connection, ...rest] = value.split("|");
  if (!connection || rest.length === 0) {
    return null;
  }
  return { connection, model: rest.join("|") };
}

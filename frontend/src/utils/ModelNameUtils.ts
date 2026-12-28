/**
 * How a model id is shown: the name only, without the `provider/` prefix an agent
 * puts in front of it (`opencode-go/deepseek-v4.1-flash`). The stored id keeps the full string,
 * because that is what the agent needs; this is display only.
 */
export function shortModel(id: string): string {
  const at = id.lastIndexOf("/");
  return at >= 0 && at < id.length - 1 ? id.slice(at + 1) : id;
}

/**
 * The name a model is shown by everywhere (pickers, badges, rows, the line under the form): the
 * provider's own name when it has one, else the id; either way without a leading `provider/` (an
 * agent may advertise the label with it too).
 */
export function modelShownName(
  id: string,
  labels?: Record<string, string>
): string {
  return shortModel(labels?.[id] ?? id);
}

/**
 * The section a model is filed under by its agent ("OpenCode Go"), from the
 * connections the page has: ``null`` when the connection or the agent names none.
 */
export function modelSection(
  connections: { id: string; model_sections?: Record<string, string> }[],
  connection: string | null | undefined,
  model: string | null | undefined
): string | null {
  if (!connection || !model) {
    return null;
  }
  return (
    connections.find((item) => item.id === connection)?.model_sections?.[
      model
    ] ?? null
  );
}

import { useModelLabels } from "@/contexts/ModelLabelsContext";
import { modelShownName } from "@/utils/ModelNameUtils";

/** How a session's model is named in badges and rows: the connection's name, else the short id. */
export function useModelName(): (
  connection: string | null | undefined,
  model: string
) => string {
  const labels = useModelLabels();
  return (connection, model) =>
    modelShownName(model, connection ? labels[connection] : undefined);
}

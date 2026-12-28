import { createContext, useContext, type ReactNode } from "react";

/** Display names by connection id, then model id: what the connections report (``model_labels``). */
export type ModelLabels = Record<string, Record<string, string>>;

interface ModelLabelsProviderProps {
  value: ModelLabels;
  children: ReactNode;
}

const ModelLabelsContext = createContext<ModelLabels>({});

export function ModelLabelsProvider({
  value,
  children,
}: ModelLabelsProviderProps) {
  return (
    <ModelLabelsContext.Provider value={value}>
      {children}
    </ModelLabelsContext.Provider>
  );
}

export function useModelLabels(): ModelLabels {
  return useContext(ModelLabelsContext);
}

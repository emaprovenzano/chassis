import { createContext, useContext, type ReactNode } from "react";

export interface ComposerSources {
  /** Project file paths for ``@`` suggestions; may be empty until loaded. */
  filePaths: string[];
  /** Ask the app to crawl the file tree; idempotent. */
  loadFiles: () => void;
}

interface ComposerSourcesProviderProps {
  value: ComposerSources;
  children: ReactNode;
}

const ComposerSourcesContext = createContext<ComposerSources>({
  filePaths: [],
  loadFiles: () => undefined,
});

export function ComposerSourcesProvider({
  value,
  children,
}: ComposerSourcesProviderProps) {
  return (
    <ComposerSourcesContext.Provider value={value}>
      {children}
    </ComposerSourcesContext.Provider>
  );
}

export function useComposerSources(): ComposerSources {
  return useContext(ComposerSourcesContext);
}

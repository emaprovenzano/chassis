import { createContext, useContext, type ReactNode } from "react";

export type ConnectionColors = Record<string, string>;

interface ConnectionColorsProviderProps {
  value: ConnectionColors;
  children: ReactNode;
}

export const DEFAULT_CONNECTION_COLORS: ConnectionColors = {
  "claude-code": "#d49a68",
  deepseek: "#6f94f2",
};

const ConnectionColorsContext = createContext<ConnectionColors>(
  DEFAULT_CONNECTION_COLORS
);

export function ConnectionColorsProvider({
  value,
  children,
}: ConnectionColorsProviderProps) {
  return (
    <ConnectionColorsContext.Provider value={value}>
      {children}
    </ConnectionColorsContext.Provider>
  );
}

export function useConnectionColors(): ConnectionColors {
  return useContext(ConnectionColorsContext);
}

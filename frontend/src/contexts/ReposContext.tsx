import { createContext, useContext, type ReactNode } from "react";
import type { RepoInfo } from "@/globals/ts/types/DataInterfaces";

interface ReposProviderProps {
  value: RepoInfo[];
  children: ReactNode;
}

/** Git state of the repos under the project root, as the file tree loaded it. */
const ReposContext = createContext<RepoInfo[]>([]);

export function ReposProvider({ value, children }: ReposProviderProps) {
  return (
    <ReposContext.Provider value={value}>{children}</ReposContext.Provider>
  );
}

export function useRepos(): RepoInfo[] {
  return useContext(ReposContext);
}

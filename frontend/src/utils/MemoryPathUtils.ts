import type { MemoryScope } from "@/globals/ts/types/DataInterfaces";

/** A file of a commit as the UI addresses it: `user:profile.md` or the project path. */
export function memoryFilePath(scope: MemoryScope, file: string): string {
  return scope === "user" ? `user:${file}` : file.replace(/^memory\//, "");
}

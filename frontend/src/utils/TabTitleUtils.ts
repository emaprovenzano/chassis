/** Tab title: `(N) chassis · project`, N being the sessions waiting in any project. */
export function tabTitle(projectName: string | null, waiting: number): string {
  const count = waiting > 0 ? `(${waiting}) ` : "";
  return projectName ? `${count}chassis · ${projectName}` : `${count}chassis`;
}

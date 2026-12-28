export interface Selection {
  active: boolean;
  checked: ReadonlySet<string>;
  toggle: (runId: string) => void;
}

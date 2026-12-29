import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { BackupRow, BackupStatus } from "@/globals/ts/types/ResInterfaces";
import { fetchBackup, listBackup } from "@/services/MemoryService";
import { relativeTime } from "@/utils/RelativeTimeUtils";
import Field from "@/components/ui/field/Field";
import Select from "@/components/ui/select/Select";

/** The dropdown's value for "no memory": a new project starts from its own skeleton. */
export const NO_MEMORY = "";

/**
 * "Import memory": the project memories of the backup repository and of the memories waiting
 * from a `.bundle` file, by name and last update. The user memory is never listed; a branch
 * already registered on this machine is disabled; waiting memories are listed first, once.
 * Nothing is shown when there is neither a backup repository nor a waiting memory.
 */
export default function ImportMemory({
  value,
  onChange,
  disabled = false,
  status: known,
  keeps = false,
}: {
  /** The chosen branch, or {@link NO_MEMORY}. */
  value: string;
  onChange: (branch: string) => void;
  disabled?: boolean;
  /** The status a parent already read: then the component does not ask for it again. */
  status?: BackupStatus;
  /** The folder already has a memory: the first option keeps it instead of starting over. */
  keeps?: boolean;
}) {
  const { t } = useTranslation("memory");
  const [own, setOwn] = useState<BackupStatus | null>(null);
  const status = known ?? own;
  const [rows, setRows] = useState<BackupRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (known) {
      return;
    }
    let active = true;
    fetchBackup().then(
      (found) => active && setOwn(found),
      () => active && setOwn(null)
    );
    return () => {
      active = false;
    };
  }, [known]);

  useEffect(() => {
    if (!status) {
      return;
    }
    const sources = [
      ...new Set([
        ...status.restorable.map((item) => item.source),
        ...(status.backup ? [status.backup] : []),
      ]),
    ];
    if (sources.length === 0) {
      return;
    }
    let active = true;
    Promise.all(
      sources.map((source) =>
        listBackup(source).then(
          (list) => list,
          () => null
        )
      )
    ).then((lists) => {
      if (!active) {
        return;
      }
      const merged: BackupRow[] = [];
      for (const list of lists) {
        for (const row of list ?? []) {
          if (
            row.kind === "project" &&
            !merged.some((seen) => seen.id === row.id)
          ) {
            merged.push(row);
          }
        }
      }
      setRows(merged);
      if (lists.every((list) => list === null)) {
        setError(t("importMemory.couldNotList"));
      }
    });
    return () => {
      active = false;
    };
  }, [status, t]);

  if (!status) {
    return null;
  }
  const sources = [
    ...new Set([
      ...status.restorable.map((item) => item.source),
      ...(status.backup ? [status.backup] : []),
    ]),
  ];
  if (sources.length === 0) {
    return null;
  }

  const waiting = new Set(status.restorable.map((item) => item.id));
  const registered = new Set(status.registered ?? []);
  const ordered = [...(rows ?? [])].sort(
    (a, b) =>
      Number(waiting.has(b.id)) - Number(waiting.has(a.id)) ||
      a.name.localeCompare(b.name)
  );
  const options = [
    {
      value: NO_MEMORY,
      label: t(keeps ? "importMemory.keep" : "importMemory.none"),
    },
    ...ordered.map((row) => ({
      value: row.branch,
      disabled: registered.has(row.id),
      title: row.branch,
      label: `${row.name} · ${relativeTime(row.updated)}${
        registered.has(row.id) ? ` · ${t("importMemory.alreadyHere")}` : ""
      }`,
    })),
  ];

  return (
    <Field
      label={t("importMemory.title")}
      hint={t(keeps ? "importMemory.keepHint" : "importMemory.hint")}
      error={error}
      stack
    >
      <Select
        label={t("importMemory.title")}
        value={value}
        options={options}
        onChange={onChange}
        disabled={disabled || rows === null || error !== null}
      />
    </Field>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";
import type { AttachmentInfo } from "@/globals/ts/types/DataInterfaces";
import i18n from "@/libs/lang/i18n";
import { currentProjectId } from "@/services/RouteService";
import {
  deleteAttachment,
  fetchDraftAttachment,
  uploadAttachment,
} from "@/services/AttachmentsService";
import { isInlineImage } from "@/utils/AttachmentUtils";
import { showWarnToast } from "@/utils/feedback/ToastUtils";

export type AttachmentStatus = "uploading" | "ready" | "failed";

export interface AttachmentItem {
  key: string;
  id?: string;
  name: string;
  size: number;
  mime: string;
  previewUrl?: string;
  status: AttachmentStatus;
}

export interface AttachmentsController {
  items: AttachmentItem[];
  uploading: boolean;
  failed: boolean;
  add: (files: ArrayLike<File>) => void;
  remove: (key: string) => void;
  retry: (key: string) => void;
  clear: () => void;
}

/** The limits of D4: what one message may carry. */
export const MAX_ATTACHMENTS = 20;
export const MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024 * 1024;

const STORAGE_BASE = "chassis.attachments.";
let nextKeyId = 0;

function attachmentStorageKey(
  draftKey: string,
  projectId: string | null = currentProjectId()
): string {
  return projectId
    ? `${STORAGE_BASE}${projectId}.${draftKey}`
    : `${STORAGE_BASE}${draftKey}`;
}

function makeKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  nextKeyId += 1;
  return `att-${nextKeyId}`;
}

interface StoredAttachment {
  id: string;
  name: string;
  size: number;
  mime: string;
}

function readStored(key: string): StoredAttachment[] {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) {
      return [];
    }
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed.filter((item): item is StoredAttachment => {
      if (item === null || typeof item !== "object") {
        return false;
      }
      const row = item as Record<string, unknown>;
      return (
        typeof row.id === "string" &&
        typeof row.name === "string" &&
        typeof row.size === "number" &&
        typeof row.mime === "string"
      );
    });
  } catch {
    return [];
  }
}

function storedOf(items: AttachmentItem[]): StoredAttachment[] {
  return items
    .filter(
      (item): item is AttachmentItem & { id: string } =>
        item.status === "ready" && typeof item.id === "string"
    )
    .map(({ id, name, size, mime }) => ({ id, name, size, mime }));
}

/** The ids of the files ready to be sent. */
export function readyAttachmentIds(items: AttachmentItem[]): string[] {
  return items
    .filter(
      (item): item is AttachmentItem & { id: string } =>
        item.status === "ready" && typeof item.id === "string"
    )
    .map((item) => item.id);
}

/** The ready files as the message event and the starting page show them. */
export function readyAttachmentInfos(
  items: AttachmentItem[]
): AttachmentInfo[] {
  return items
    .filter(
      (item): item is AttachmentItem & { id: string } =>
        item.status === "ready" && typeof item.id === "string"
    )
    .map(({ id, name, size, mime }) => ({ id, name, size, mime }));
}

/**
 * The attachments of one draft (`draftKey`, next to the text draft): upload them, keep the ready
 * ones in localStorage, remove or retry one, and clear them after a send.
 */
function restoredItems(stored: StoredAttachment[]): AttachmentItem[] {
  return stored.map((item) => ({
    key: item.id,
    id: item.id,
    name: item.name,
    size: item.size,
    mime: item.mime,
    status: "ready" as const,
  }));
}

export function useAttachments(draftKey: string): AttachmentsController {
  const storageKey = attachmentStorageKey(draftKey);
  const [items, setItems] = useState<AttachmentItem[]>(() =>
    restoredItems(readStored(storageKey))
  );
  const itemsRef = useRef<AttachmentItem[]>(items);
  const filesRef = useRef<Map<string, File>>(new Map());

  const persist = useCallback(
    (next: AttachmentItem[]) => {
      try {
        const stored = storedOf(next);
        if (stored.length > 0) {
          window.localStorage.setItem(storageKey, JSON.stringify(stored));
        } else {
          window.localStorage.removeItem(storageKey);
        }
      } catch {
        // Storage may be unavailable (private mode, quota); attachments still work this session.
      }
    },
    [storageKey]
  );

  const update = useCallback(
    (mutate: (current: AttachmentItem[]) => AttachmentItem[]) => {
      const next = mutate(itemsRef.current);
      itemsRef.current = next;
      setItems(next);
      persist(next);
    },
    [persist]
  );

  const uploadOne = useCallback(
    async (key: string, file: File) => {
      try {
        const info = await uploadAttachment(file, file.name);
        if (!filesRef.current.has(key)) {
          // Removed while it was uploading: its draft on the server goes too.
          void deleteAttachment(info.id).catch(() => undefined);
          return;
        }
        filesRef.current.delete(key);
        let previewUrl: string | undefined;
        if (isInlineImage(info.mime)) {
          previewUrl =
            itemsRef.current.find((item) => item.key === key)?.previewUrl ??
            URL.createObjectURL(file);
        }
        const existingPreview = itemsRef.current.find(
          (item) => item.key === key
        )?.previewUrl;
        if (existingPreview && existingPreview !== previewUrl) {
          URL.revokeObjectURL(existingPreview);
        }
        update((current) =>
          current.map((item) =>
            item.key === key
              ? {
                  ...item,
                  id: info.id,
                  name: info.name,
                  size: info.size,
                  mime: info.mime,
                  previewUrl,
                  status: "ready",
                }
              : item
          )
        );
      } catch {
        if (!filesRef.current.has(key)) {
          return;
        }
        update((current) =>
          current.map((item) =>
            item.key === key ? { ...item, status: "failed" } : item
          )
        );
      }
    },
    [update]
  );

  const add = useCallback(
    (files: ArrayLike<File>) => {
      const incoming = Array.from(files);
      if (incoming.length === 0) {
        return;
      }
      const current = itemsRef.current;
      let slots = MAX_ATTACHMENTS - current.length;
      if (slots <= 0) {
        showWarnToast(i18n.t("chat:attachments.tooMany"));
        return;
      }
      let askedTooMany = false;
      const accepted: { item: AttachmentItem; file: File }[] = [];
      for (const file of incoming) {
        if (file.size > MAX_ATTACHMENT_BYTES) {
          showWarnToast(
            i18n.t("chat:attachments.tooLarge", { name: file.name })
          );
          continue;
        }
        if (slots <= 0) {
          if (!askedTooMany) {
            showWarnToast(i18n.t("chat:attachments.tooMany"));
            askedTooMany = true;
          }
          continue;
        }
        slots -= 1;
        const previewUrl = file.type.startsWith("image/")
          ? URL.createObjectURL(file)
          : undefined;
        const key = makeKey();
        const item: AttachmentItem = {
          key,
          name: file.name,
          size: file.size,
          mime: file.type,
          previewUrl,
          status: "uploading",
        };
        filesRef.current.set(key, file);
        accepted.push({ item, file });
      }
      if (accepted.length === 0) {
        return;
      }
      update((list) => [...list, ...accepted.map(({ item }) => item)]);
      for (const { item, file } of accepted) {
        void uploadOne(item.key, file);
      }
    },
    [update, uploadOne]
  );

  const remove = useCallback(
    (key: string) => {
      const item = itemsRef.current.find((row) => row.key === key);
      if (!item) {
        return;
      }
      filesRef.current.delete(key);
      if (item.previewUrl) {
        URL.revokeObjectURL(item.previewUrl);
      }
      update((current) => current.filter((row) => row.key !== key));
      if (item.id && item.status === "ready") {
        void deleteAttachment(item.id).catch(() => undefined);
      }
    },
    [update]
  );

  const retry = useCallback(
    (key: string) => {
      const file = filesRef.current.get(key);
      const item = itemsRef.current.find((row) => row.key === key);
      if (!file || !item || item.status !== "failed") {
        return;
      }
      update((current) =>
        current.map((row) =>
          row.key === key ? { ...row, status: "uploading" } : row
        )
      );
      void uploadOne(key, file);
    },
    [update, uploadOne]
  );

  const clear = useCallback(() => {
    for (const item of itemsRef.current) {
      if (item.previewUrl) {
        URL.revokeObjectURL(item.previewUrl);
      }
    }
    filesRef.current.clear();
    update(() => []);
  }, [update]);

  // A reload: the stored files are already shown, and one the server no longer has is dropped.
  useEffect(() => {
    let alive = true;
    const stored = readStored(storageKey);
    if (stored.length === 0) {
      return () => {
        alive = false;
      };
    }
    for (const item of stored) {
      void (async () => {
        const result = await fetchDraftAttachment(
          item.id,
          isInlineImage(item.mime)
        );
        if (!alive) {
          return;
        }
        if (result.state === "missing") {
          update((current) => current.filter((row) => row.id !== item.id));
          return;
        }
        if (result.state === "ok" && result.blob && isInlineImage(item.mime)) {
          const url = URL.createObjectURL(result.blob);
          if (!alive) {
            URL.revokeObjectURL(url);
            return;
          }
          let used = false;
          update((current) =>
            current.map((row) => {
              if (row.id !== item.id) {
                return row;
              }
              used = true;
              if (row.previewUrl) {
                URL.revokeObjectURL(row.previewUrl);
              }
              return { ...row, previewUrl: url };
            })
          );
          if (!used) {
            URL.revokeObjectURL(url);
          }
        }
      })();
    }
    return () => {
      alive = false;
    };
  }, [storageKey, update]);

  useEffect(
    () => () => {
      for (const item of itemsRef.current) {
        if (item.previewUrl) {
          URL.revokeObjectURL(item.previewUrl);
        }
      }
      filesRef.current.clear();
    },
    []
  );

  return {
    items,
    uploading: items.some((item) => item.status === "uploading"),
    failed: items.some((item) => item.status === "failed"),
    add,
    remove,
    retry,
    clear,
  };
}

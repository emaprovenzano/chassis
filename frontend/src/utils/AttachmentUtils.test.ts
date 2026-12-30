import { describe, expect, it } from "vitest";
import {
  attachmentIconKind,
  formatAttachmentSize,
  isInlineImage,
} from "./AttachmentUtils";

describe("AttachmentUtils", () => {
  it("knows the four image types sent inline", () => {
    for (const mime of ["image/png", "image/jpeg", "image/gif", "image/webp"]) {
      expect(isInlineImage(mime)).toBe(true);
    }
    expect(isInlineImage("image/svg+xml")).toBe(false);
    expect(isInlineImage("application/pdf")).toBe(false);
    expect(isInlineImage(undefined)).toBe(false);
  });

  it("picks an icon from the type, else from the extension", () => {
    expect(attachmentIconKind("a.png", "image/png")).toBe("image");
    expect(attachmentIconKind("a.pdf")).toBe("pdf");
    expect(attachmentIconKind("a.mp4")).toBe("video");
    expect(attachmentIconKind("a.mp3")).toBe("audio");
    expect(attachmentIconKind("a.zip")).toBe("zip");
    expect(attachmentIconKind("a.ts")).toBe("code");
    expect(attachmentIconKind("a.md")).toBe("text");
    expect(attachmentIconKind("a.unknown")).toBe("file");
  });

  it("formats sizes in short units", () => {
    expect(formatAttachmentSize(500)).toBe("500 B");
    expect(formatAttachmentSize(1536)).toBe("1.5 KB");
    expect(formatAttachmentSize(2 * 1024 * 1024)).toBe("2 MB");
  });
});

import { describe, expect, it } from "vitest";
import { convertBackupUrl, protocolOf } from "./BackupUrlUtils";

describe("convertBackupUrl", () => {
  it("turns an HTTPS address into the SSH one, with or without .git", () => {
    expect(convertBackupUrl("https://github.com/me/mem.git", "ssh")).toBe(
      "git@github.com:me/mem.git"
    );
    expect(convertBackupUrl("https://git.example.org/me/mem", "ssh")).toBe(
      "git@git.example.org:me/mem.git"
    );
  });

  it("turns an SSH address into the HTTPS one", () => {
    expect(convertBackupUrl("git@github.com:me/mem.git", "https")).toBe(
      "https://github.com/me/mem.git"
    );
    expect(convertBackupUrl("ssh://git@host.test/me/mem", "https")).toBe(
      "https://host.test/me/mem.git"
    );
  });

  it("leaves what it cannot read alone", () => {
    expect(convertBackupUrl("", "ssh")).toBeNull();
    expect(convertBackupUrl("/srv/backups/mem.git", "ssh")).toBeNull();
    expect(convertBackupUrl("https://github.com/onlyowner", "ssh")).toBeNull();
    expect(convertBackupUrl("git@github.com:me/mem.git", "ssh")).toBeNull();
  });
});

describe("protocolOf", () => {
  it("reads the tab from the address", () => {
    expect(protocolOf("https://h/o/r")).toBe("https");
    expect(protocolOf("git@h:o/r.git")).toBe("ssh");
    expect(protocolOf("/tmp/x.git")).toBeNull();
  });
});

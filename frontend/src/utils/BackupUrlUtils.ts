export type BackupProtocol = "https" | "ssh";

/** The tab an address belongs to; `null` when it says nothing (empty, a local path). */
export function protocolOf(url: string): BackupProtocol | null {
  const text = url.trim().toLowerCase();
  if (/^https?:\/\//.test(text)) return "https";
  if (text.startsWith("ssh://") || /^[\w.-]+@[\w.-]+:/.test(text)) return "ssh";
  return null;
}

const HTTPS_FORM = /^https?:\/\/([\w.-]+)\/([^\s?#]+?)(?:\.git)?\/?$/i;
const SCP_FORM = /^[\w.-]+@([\w.-]+):([^\s:]+?)(?:\.git)?\/?$/;
const SSH_FORM = /^ssh:\/\/[\w.-]+@([\w.-]+)\/([^\s:]+?)(?:\.git)?\/?$/i;

/**
 * The same repository written for the other tab (`https://host/owner/repo` and
 * `git@host:owner/repo.git`, any host); `null` when the address is not that shape (a local path,
 * a port, nothing typed yet) and is better left as it is.
 */
export function convertBackupUrl(
  url: string,
  to: BackupProtocol
): string | null {
  const text = url.trim();
  if (to === "ssh") {
    const found = HTTPS_FORM.exec(text);
    return found && found[2].includes("/")
      ? `git@${found[1]}:${found[2]}.git`
      : null;
  }
  const found = SCP_FORM.exec(text) ?? SSH_FORM.exec(text);
  return found && found[2].includes("/")
    ? `https://${found[1]}/${found[2]}.git`
    : null;
}

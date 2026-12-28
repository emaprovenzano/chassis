import i18n from "@/libs/lang/i18n";

/**
 * Every answer of the backend as one sentence in the user's language.
 *
 * The backend says which case it is (`key_refused`, `command_empty`, `module_missing`, …); the
 * raw text travels in `details` and is shown only behind "Dettagli".
 */
export function connectionMessage(
  code: string | null | undefined
): string | null {
  switch (code) {
    case "ok":
      return i18n.t("settings:providerMessages.connectedTheServerAnswered");
    case "key_refused":
      return i18n.t("settings:providerMessages.theKeyWasRefused");
    case "wrong_address":
      return i18n.t("settings:providerMessages.wrongAddressTheServer");
    case "unknown_model":
      return i18n.t("settings:providerMessages.theServerDoesNot");
    case "unreachable":
      return i18n.t("settings:providerMessages.theServerIsNot");
    case "no_model":
      return i18n.t("settings:providerMessages.chooseAModelFirst");
    case "command_empty":
      return i18n.t("settings:providerMessages.theCommandPrintedNo");
    case "command_failed":
      return i18n.t("settings:providerMessages.theCommandFailed");
    case "no_key":
      return i18n.t("settings:providerMessages.noKeyFound");
    case "module_missing":
      return i18n.t("settings:providerMessages.theKeyringModuleIs");
    case "keyring_unavailable":
      return i18n.t("settings:providerMessages.theKeyringCannotBe");
    case "insecure_backend":
      return i18n.t("settings:providerMessages.noSecureKeyringOn");
    case "no_backend":
      return i18n.t("settings:providerMessages.noKeyringOnThis");
    case "failed":
      return i18n.t("settings:providerMessages.theRequestDidNot");
    case "redirected":
      return i18n.t("settings:providerMessages.theServerRedirects");
    default:
      return null;
  }
}

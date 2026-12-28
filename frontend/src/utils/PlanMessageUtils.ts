import i18n from "@/libs/lang/i18n";
import type { PlanMessage } from "@/globals/ts/types/ResInterfaces";

/** The message in the language of the interface; the server's English text when it has no entry. */
export function planMessageText(message: PlanMessage): string {
  return i18n.t(`project:planMessages.${message.code}`, {
    ...message.params,
    defaultValue: message.text,
  });
}

import { beforeAll, describe, expect, it } from "vitest";
import i18n from "@/libs/lang/i18n";
import { connectionMessage } from "./ProviderMessagesUtils";

/** The probe never follows a redirect, so the key is never sent to another host. */
describe("connectionMessage", () => {
  beforeAll(async () => {
    await i18n.changeLanguage("en");
  });

  it("says the key was not sent to the address the server redirects to", () => {
    expect(connectionMessage("redirected")).toBe(
      "The server sent the request to another address. chassis does not follow it, so your key is not sent there: put the final address in the URL field (see Details)."
    );
  });

  it("has no sentence for a case it does not know", () => {
    expect(connectionMessage("nope")).toBeNull();
    expect(connectionMessage(null)).toBeNull();
  });
});

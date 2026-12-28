// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { setLanguage } from "@/libs/lang/i18n";
import UserBubble from "./UserBubble";

afterEach(async () => {
  cleanup();
  await setLanguage("en");
});

describe("UserBubble", () => {
  it("labels the bubble and renders its children", () => {
    const { container } = render(<UserBubble>count the files</UserBubble>);

    expect(container.querySelector(".msg-u .who")?.textContent).toBe("You");
    expect(screen.getByText("count the files")).toBeTruthy();
  });

  it("says Tu in Italian", async () => {
    await setLanguage("it");
    const { container } = render(<UserBubble>conta i file</UserBubble>);

    expect(container.querySelector(".msg-u .who")?.textContent).toBe("Tu");
  });
});

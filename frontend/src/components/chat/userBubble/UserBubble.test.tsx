// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setLanguage } from "@/libs/lang/i18n";
import {
  downloadAttachment,
  downloadDraft,
} from "@/services/AttachmentsService";
import { saveBlob } from "@/utils/DownloadUtils";
import UserBubble from "./UserBubble";

vi.mock("@/services/AttachmentsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/AttachmentsService")>()),
  downloadAttachment: vi.fn(),
  downloadDraft: vi.fn(),
}));
vi.mock("@/utils/DownloadUtils", () => ({ saveBlob: vi.fn() }));

const IMAGE = {
  id: "att-0123456789abcdef",
  name: "pixel.png",
  size: 120,
  mime: "image/png",
};
const PDF = {
  id: "att-fedcba9876543210",
  name: "doc.pdf",
  size: 2048,
  mime: "application/pdf",
};

afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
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

  it("shows the sent files under the text without a remove button", () => {
    const { container } = render(
      <UserBubble attachments={[IMAGE, PDF]} sessionId="S-1">
        look at these
      </UserBubble>
    );

    expect(screen.getByText("look at these")).toBeTruthy();
    expect(screen.getByText("pixel.png")).toBeTruthy();
    expect(screen.getByText("doc.pdf")).toBeTruthy();
    expect(container.querySelectorAll(".att-card")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: /Remove/ })).toBeNull();
  });

  it("shows a bubble with only files", () => {
    const { container } = render(
      <UserBubble attachments={[PDF]} sessionId="S-1" />
    );

    expect(container.querySelector(".msg-u .who")?.textContent).toBe("You");
    expect(container.querySelector(".msg-u__text")).toBeNull();
    expect(screen.getByText("doc.pdf")).toBeTruthy();
  });

  it("opens an image large in the modal and closes it on Escape", () => {
    render(<UserBubble attachments={[IMAGE]} sessionId="S-1" />);

    fireEvent.click(screen.getByRole("button", { name: "pixel.png" }));

    const dialog = screen.getByRole("dialog");
    const img = dialog.querySelector("img");
    expect(img?.getAttribute("src")).toBe(
      "/api/sessions/S-1/attachments/att-0123456789abcdef"
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("downloads another file", async () => {
    const blob = new Blob(["pdf"]);
    vi.mocked(downloadAttachment).mockResolvedValue({ blob, name: "doc.pdf" });
    render(<UserBubble attachments={[PDF]} sessionId="S-1" />);

    fireEvent.click(screen.getByRole("button", { name: "doc.pdf" }));

    await waitFor(() =>
      expect(downloadAttachment).toHaveBeenCalledWith(
        "S-1",
        "att-fedcba9876543210"
      )
    );
    expect(saveBlob).toHaveBeenCalledWith(blob, "doc.pdf");
  });

  it("uses the draft route on the starting page", () => {
    render(<UserBubble attachments={[IMAGE]} />);

    fireEvent.click(screen.getByRole("button", { name: "pixel.png" }));
    expect(
      screen.getByRole("dialog").querySelector("img")?.getAttribute("src")
    ).toBe("/api/attachments/att-0123456789abcdef");
    expect(downloadDraft).not.toHaveBeenCalled();
  });
});

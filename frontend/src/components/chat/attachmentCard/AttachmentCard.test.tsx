// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setLanguage } from "@/libs/lang/i18n";
import AttachmentCard from "./AttachmentCard";

afterEach(async () => {
  cleanup();
  await setLanguage("en");
});

describe("AttachmentCard", () => {
  it("shows the name on one line with the full name in title, and the size", () => {
    const { container } = render(
      <AttachmentCard name="report.pdf" size={1536} mime="application/pdf" />
    );

    const name = container.querySelector(".att-card__name") as HTMLElement;
    expect(name.textContent).toBe("report.pdf");
    expect(name.getAttribute("title")).toBe("report.pdf");
    expect(screen.getByText("1.5 KB")).toBeTruthy();
    expect(container.querySelector(".att-card__remove")).toBeNull();
  });

  it("shows the thumbnail of an image", () => {
    const { container } = render(
      <AttachmentCard
        name="pixel.png"
        size={10}
        mime="image/png"
        previewUrl="blob:pixel"
      />
    );

    const img = container.querySelector("img.att-card__img");
    expect(img?.getAttribute("src")).toBe("blob:pixel");
  });

  it("shows the path as second line for an @ file", () => {
    render(<AttachmentCard name="app.ts" path="src/app.ts" />);

    expect(screen.getByText("src/app.ts")).toBeTruthy();
    expect(screen.queryByText(/B$/)).toBeNull();
  });

  it("has a visible remove button labelled with the name", () => {
    const onRemove = vi.fn();
    render(<AttachmentCard name="notes.txt" onRemove={onRemove} />);

    const button = screen.getByRole("button", { name: "Remove notes.txt" });
    expect(button.textContent).toBe("×");
    fireEvent.click(button);
    expect(onRemove).toHaveBeenCalledTimes(1);
  });

  it("shows a spinner while uploading", () => {
    render(
      <AttachmentCard
        name="big.bin"
        status="uploading"
        onRemove={() => undefined}
      />
    );

    expect(screen.getByRole("progressbar")).toBeTruthy();
  });

  it("marks a failed upload, replaces the size and puts an icon-only retry in the square", () => {
    const onRetry = vi.fn();
    const { container } = render(
      <AttachmentCard
        name="big.bin"
        size={100}
        status="failed"
        onRetry={onRetry}
      />
    );

    expect(container.querySelector(".att-card--failed")).toBeTruthy();
    const failed = screen.getByText("Upload failed");
    expect(failed.getAttribute("title")).toBe("Upload failed");
    expect(failed.closest(".att-card__body")).not.toBeNull();
    expect(screen.queryByText("100 B")).toBeNull();

    const retry = screen.getByRole("button", { name: "Try again" });
    expect(retry.getAttribute("title")).toBe("Try again");
    expect(retry.textContent).toBe("");
    expect(retry.querySelector("svg")).toBeTruthy();
    expect(container.querySelector(".att-card__thumb")?.contains(retry)).toBe(
      true
    );
    expect(screen.queryByText("Try again")).toBeNull();
    fireEvent.click(retry);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("shows the full Italian error in the title while the meta can ellipsize", async () => {
    await setLanguage("it");
    render(
      <AttachmentCard
        name="big.bin"
        status="failed"
        onRetry={() => undefined}
      />
    );

    const failed = screen.getByText("Caricamento non riuscito");
    expect(failed.getAttribute("title")).toBe("Caricamento non riuscito");
    const retry = screen.getByRole("button", { name: "Riprova" });
    expect(retry.getAttribute("title")).toBe("Riprova");
    expect(retry.textContent).toBe("");
  });

  it("opens a sent card from its name", () => {
    const onOpen = vi.fn();
    render(
      <AttachmentCard name="photo.png" mime="image/png" onOpen={onOpen} />
    );

    fireEvent.click(screen.getByRole("button", { name: "photo.png" }));
    expect(onOpen).toHaveBeenCalledTimes(1);
  });
});

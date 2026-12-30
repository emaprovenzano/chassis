// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import AttachmentCard from "./AttachmentCard";

afterEach(cleanup);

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

  it("marks a failed upload, replaces the size and offers a retry", () => {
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
    expect(screen.getByText("Upload failed")).toBeTruthy();
    expect(screen.queryByText("100 B")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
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

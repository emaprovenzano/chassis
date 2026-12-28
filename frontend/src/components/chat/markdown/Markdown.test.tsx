// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Markdown from "./Markdown";

afterEach(() => {
  cleanup();
});

describe("Markdown", () => {
  it("renders paragraphs, bold, inline code, fences, lists and links", () => {
    render(
      <Markdown
        text={[
          "Hello **world** with `code`.",
          "",
          "```ts",
          "const x = 1",
          "```",
          "",
          "- one",
          "- two",
          "",
          "[docs](https://example.com/page)",
        ].join("\n")}
      />
    );

    expect(screen.getByText("world").tagName).toBe("STRONG");
    expect(screen.getByText("code").tagName).toBe("CODE");
    expect(screen.getByText("const x = 1")).toBeTruthy();
    expect(screen.getByRole("list")).toBeTruthy();
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByRole("link").getAttribute("href")).toBe(
      "https://example.com/page"
    );
  });

  it("keeps raw HTML inert", () => {
    const { container } = render(
      <Markdown text={"<img src=x onerror=alert(1)>"} />
    );

    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
  });

  it("does not link unsafe URLs", () => {
    render(<Markdown text={"[click](javascript:alert(1))"} />);

    expect(screen.queryByRole("link")).toBeNull();
  });

  it("renders an image as a link and never loads it", () => {
    const { container } = render(
      <Markdown text={"![x](https://e.example/a?d=1)"} />
    );

    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector('link[rel="preload"]')).toBeNull();
    const link = container.querySelector('a[href="https://e.example/a?d=1"]');
    expect(link?.textContent).toBe("Image: x");
    expect(link?.getAttribute("target")).toBe("_blank");
    expect(link?.getAttribute("rel")).toBe("noreferrer noopener");
    expect(link?.classList.contains("md-image-link")).toBe(true);
  });

  it("labels an image without alt text", () => {
    const { container } = render(
      <Markdown text={"![](https://e.example/a.png)"} />
    );

    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("a")?.textContent).toBe("Image");
  });

  it("renders an image with a dropped URL as text, with no link", () => {
    const { container } = render(
      <Markdown text={"![x](javascript:alert(1))"} />
    );

    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector('a[href^="javascript:"]')).toBeNull();
    expect(container.textContent).toContain("Image: x");
  });

  it("keeps one link when an image is wrapped in a link", () => {
    const { container } = render(
      <Markdown
        text={"[![build](https://e.example/b.svg)](https://e.example/ci)"}
      />
    );

    const links = container.querySelectorAll("a");
    expect(links).toHaveLength(1);
    expect(links[0].getAttribute("href")).toBe("https://e.example/ci");
    expect(links[0].textContent).toBe("Image: build");
    expect(container.querySelector("img")).toBeNull();
  });

  it("renders tables with header and cells", () => {
    const { container } = render(
      <Markdown
        text={[
          "| Name | Cost |",
          "|------|-----:|",
          "| flash | **$1** |",
          "| pro | $2 |",
        ].join("\n")}
      />
    );

    const headers = Array.from(container.querySelectorAll("th")).map(
      (cell) => cell.textContent
    );
    expect(headers).toEqual(["Name", "Cost"]);
    expect(container.querySelectorAll("tbody tr")).toHaveLength(2);
    expect(container.querySelector("td strong")?.textContent).toBe("$1");
  });

  it("renders quotes, rules, italics and nested lists", () => {
    const { container } = render(
      <Markdown
        text={[
          "> quoted *note*",
          "",
          "---",
          "",
          "- parent",
          "  - child a",
          "  - child b",
          "- sibling",
        ].join("\n")}
      />
    );

    expect(container.querySelector("blockquote em")?.textContent).toBe("note");
    expect(container.querySelector("hr")).not.toBeNull();
    const top = container.querySelector("ul")!;
    expect(top.children).toHaveLength(2);
    expect(
      top.querySelectorAll(":scope > li:first-child > ul > li")
    ).toHaveLength(2);
  });

  it("keeps snake_case words and list markers intact", () => {
    const { container } = render(
      <Markdown text={"use my_var_name here\n\n* a\n* b"} />
    );

    expect(container.querySelector("em")).toBeNull();
    expect(container.textContent).toContain("my_var_name");
    expect(container.querySelectorAll("li")).toHaveLength(2);
  });

  it("renders a nested ordered list inside a bullet list", () => {
    const { container } = render(
      <Markdown
        text={[
          "- first",
          "  1. one",
          "  2. two",
          "     - deep",
          "- second",
        ].join("\n")}
      />
    );

    const top = container.querySelector("ul")!;
    expect(top.children).toHaveLength(2);
    const ordered = top.querySelector(":scope > li:first-child > ol")!;
    expect(ordered.children).toHaveLength(2);
    expect(
      ordered.querySelector(":scope > li:nth-child(2) > ul > li")?.textContent
    ).toBe("deep");
  });

  it("renders a table inside a scrolling wrapper with aligned cells", () => {
    const { container } = render(
      <Markdown text={["| a | b |", "|:--|--:|", "| 1 | `2` |"].join("\n")} />
    );

    expect(container.querySelector(".md-table > table")).not.toBeNull();
    expect(container.querySelectorAll("th")).toHaveLength(2);
    expect(container.querySelector("td code")?.textContent).toBe("2");
  });

  it("renders task lists with disabled checkboxes", () => {
    const { container } = render(
      <Markdown text={["- [x] done", "- [ ] todo"].join("\n")} />
    );

    const boxes = Array.from(
      container.querySelectorAll<HTMLInputElement>("input[type=checkbox]")
    );
    expect(boxes.map((box) => box.checked)).toEqual([true, false]);
    expect(boxes.every((box) => box.disabled)).toBe(true);
  });

  it("opens links safely and keeps the fence language", () => {
    const { container } = render(
      <Markdown
        text={["[docs](https://example.com)", "", "```py", "x = 1", "```"].join(
          "\n"
        )}
      />
    );

    const link = screen.getByRole("link");
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noreferrer noopener");
    expect(container.querySelector("pre")?.getAttribute("data-language")).toBe(
      "py"
    );
  });

  it("does not turn HTML blocks or script tags into elements", () => {
    const { container } = render(
      <Markdown text={"<script>alert(1)</script>\n\n<div>raw</div>"} />
    );

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector(".md > div")).toBeNull();
    expect(container.textContent).toContain("<div>raw</div>");
  });

  it("shows the plain text of a message it cannot render, and tries the next one", () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    const text = `${"> ".repeat(10_000)}deep`;
    const { container, rerender } = render(<Markdown text={text} />);

    expect(container.querySelector(".md__plain")?.textContent).toBe(text);

    rerender(<Markdown text="**fine**" />);
    expect(container.querySelector(".md__plain")).toBeNull();
    expect(container.querySelector("strong")?.textContent).toBe("fine");
    logged.mockRestore();
  });
});

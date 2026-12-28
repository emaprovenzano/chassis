import "./Markdown.scss";
import { createContext, useContext, type ComponentProps } from "react";
import { useTranslation } from "react-i18next";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import CodeBlock from "@/components/ui/codeBlock/CodeBlock";
import MarkdownBoundary from "./MarkdownBoundary";

interface MarkdownProps {
  text: string;
}

/** True inside the `<a>` of a markdown link: an image there must not open a second link. */
const InsideLink = createContext(false);

interface HastNode {
  type?: string;
  tagName?: string;
  properties?: { alt?: unknown };
  children?: HastNode[];
}

/** The alt of the image, when the node's only child is an image; undefined otherwise. */
function onlyImageAlt(node: unknown): string | undefined {
  const children = (node as HastNode | undefined)?.children;
  const image = children?.length === 1 ? children[0] : undefined;
  if (image?.type !== "element" || image.tagName !== "img") {
    return undefined;
  }
  return typeof image.properties?.alt === "string" ? image.properties.alt : "";
}

/** The `language-xxx` class react-markdown puts on the `<code>` of a fence. */
function fenceLanguage(node: unknown): string | undefined {
  const code = (
    node as { children?: { properties?: { className?: unknown } }[] }
  )?.children?.[0];
  const classes = code?.properties?.className;
  const found = Array.isArray(classes)
    ? classes.find((name) => String(name).startsWith("language-"))
    : undefined;
  return found ? String(found).slice("language-".length) : undefined;
}

/** Headings stop at h3: the chat is not a document. */
function heading(level: 1 | 2 | 3) {
  const Tag = `h${level}` as const;
  return function Heading({ children }: ComponentProps<"h1">) {
    return <Tag>{children}</Tag>;
  };
}

/**
 * An image in an agent's reply never loads: it becomes a link (or plain text when the URL is not
 * http/https) so prompt injection cannot make the browser call an external host.
 */
function ImageLink({ src, alt }: ComponentProps<"img">) {
  const { t } = useTranslation("chat");
  const inside = useContext(InsideLink);
  const label = alt ? t("markdown.image", { alt }) : t("markdown.imageNoAlt");
  if (inside) {
    return <span>{label}</span>;
  }
  const href = src && /^https?:\/\//i.test(src) ? src : undefined;
  if (!href) {
    return <span>{label}</span>;
  }
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className="md-image-link"
    >
      {label}
    </a>
  );
}

/**
 * A link whose only content is an image keeps one `<a>`: the outer link with the image's label as
 * text, so the page never nests a link inside a link.
 */
function MarkdownLink({
  href,
  children,
  node,
}: ComponentProps<"a"> & { node?: unknown }) {
  const { t } = useTranslation("chat");
  const alt = onlyImageAlt(node);
  if (alt !== undefined) {
    const label = alt ? t("markdown.image", { alt }) : t("markdown.imageNoAlt");
    if (!href) {
      return <span>{label}</span>;
    }
    return (
      <a href={href} target="_blank" rel="noreferrer noopener">
        {label}
      </a>
    );
  }
  return (
    <InsideLink.Provider value={true}>
      <a href={href} target="_blank" rel="noreferrer noopener">
        {children}
      </a>
    </InsideLink.Provider>
  );
}

const components: Components = {
  h1: heading(1),
  h2: heading(2),
  h3: heading(3),
  h4: heading(3),
  h5: heading(3),
  h6: heading(3),
  pre: ({ node, children }) => (
    <CodeBlock data-language={fenceLanguage(node)}>{children}</CodeBlock>
  ),
  a: MarkdownLink,
  img: ImageLink,
  table: ({ children }) => (
    <div className="md-table">
      <table>{children}</table>
    </div>
  ),
};

/**
 * Markdown of assistant messages, rendered by react-markdown with GitHub tables, task lists and
 * strikethrough (remark-gfm): paragraphs, headings, fences, nested lists, quotes, links, inline
 * styles.
 *
 * Everything becomes React elements, never raw HTML (no rehype-raw): a model reply containing
 * markup shows it as text and cannot inject nodes into the page. react-markdown's default URL
 * filter drops links whose scheme is not http, https, mailto and the like (`javascript:`).
 * Images are never loaded: they render as a link to their URL, or as plain text; a link around an
 * image stays one link, never a link inside a link.
 */
export default function Markdown({ text }: MarkdownProps) {
  return (
    <div className="md">
      <MarkdownBoundary text={text}>
        <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
          {text}
        </ReactMarkdown>
      </MarkdownBoundary>
    </div>
  );
}

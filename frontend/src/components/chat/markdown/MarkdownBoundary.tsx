import { Component, type ReactNode } from "react";

interface MarkdownBoundaryProps {
  /** The text itself: shown as it is when its markdown cannot be rendered. */
  text: string;
  children: ReactNode;
}

interface MarkdownBoundaryState {
  /** The text that failed; another one is tried again. */
  failed: string | null;
}

/**
 * Keeps one message from taking the page down: thousands of nested quotes make the renderer run out
 * of stack. React has no hook for this, so it is a class.
 */
export default class MarkdownBoundary extends Component<
  MarkdownBoundaryProps,
  MarkdownBoundaryState
> {
  state: MarkdownBoundaryState = { failed: null };

  static getDerivedStateFromError(): Partial<MarkdownBoundaryState> {
    return { failed: "" };
  }

  static getDerivedStateFromProps(
    props: MarkdownBoundaryProps,
    state: MarkdownBoundaryState
  ): MarkdownBoundaryState | null {
    if (state.failed === "") {
      return { failed: props.text };
    }
    return state.failed !== null && state.failed !== props.text
      ? { failed: null }
      : null;
  }

  render(): ReactNode {
    return this.state.failed === null ? (
      this.props.children
    ) : (
      <p className="md__plain">{this.props.text}</p>
    );
  }
}

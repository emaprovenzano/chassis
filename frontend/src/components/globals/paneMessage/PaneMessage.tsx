import "./PaneMessage.scss";

/** A whole pane that says one thing: nothing selected, loading, not found. */
export default function PaneMessage({
  title,
  hint,
}: {
  title: string;
  hint?: string;
}) {
  return (
    <div className="pane-message">
      <span className="pane-message__title">{title}</span>
      {hint && <span className="pane-message__hint">{hint}</span>}
    </div>
  );
}

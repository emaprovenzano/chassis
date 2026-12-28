import "./RenameInput.scss";

interface RenameInputProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  onCommit: () => void;
  onCancel: () => void;
}

/** The in-place title editor of a session: Enter saves, Escape or leaving the field cancels. */
export default function RenameInput({
  label,
  value,
  onChange,
  onCommit,
  onCancel,
}: RenameInputProps) {
  return (
    <input
      className="rename-input"
      aria-label={label}
      value={value}
      autoFocus
      onClick={(event) => event.stopPropagation()}
      onChange={(event) => onChange(event.target.value)}
      onKeyDown={(event) => {
        event.stopPropagation();
        if (event.key === "Enter") {
          event.preventDefault();
          onCommit();
        } else if (event.key === "Escape") {
          event.preventDefault();
          onCancel();
        }
      }}
      onBlur={onCancel}
    />
  );
}

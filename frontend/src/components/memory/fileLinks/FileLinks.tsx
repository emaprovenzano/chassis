interface FileLinksProps {
  /** The files as the UI addresses them (`memoryFilePath`). */
  paths: string[];
  onOpen: (path: string) => void;
}

/** The files of a change on one line (an ellipsis cuts it), each a link that opens the file. */
export default function FileLinks({ paths, onOpen }: FileLinksProps) {
  return (
    <span className="mem-files">
      {paths.map((path, index) => (
        <span key={path}>
          {index > 0 && ", "}
          <button
            type="button"
            className="mem-link mem-path"
            onClick={() => onOpen(path)}
          >
            {path}
          </button>
        </span>
      ))}
    </span>
  );
}

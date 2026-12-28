// Import boundaries: which layer may import which.
// Flat ESLint config, added at the end of the project's `eslint.config.js`. It reads the import text only:
// type-only imports (`allowTypeImports`) and test files (`*.test.*`, `*.spec.*`, which import the api to mock it) are not checked.
// ESLint keeps one set of options per rule and file (the last block wins), so each block lists every restriction that applies to its files.
// Relative imports are matched as written, so there is one block per folder depth under src/ (up to MAX_DEPTH).
import tseslint from "typescript-eslint";

const MAX_DEPTH = 8;
const EXT = "{ts,tsx}";
const TESTS = ["**/*.test.*", "**/*.spec.*"];

const HOOKS = {
  name: "react-redux",
  importNames: ["useDispatch", "useSelector"],
  message: "use useAppDispatch/useAppSelector from @/redux/config/CustomHooks",
  allowTypeImports: true,
};
const TOAST = {
  name: "react-toastify",
  importNames: ["toast"],
  message: "show toasts through @/utils/feedback/ToastUtils, not toast()",
  allowTypeImports: true,
};

// `d`: folders between src/ and the importing file.
const restrict = (d, { client, api, ui, hooks, toast }) => {
  const ups = (n) => (n === 0 ? "\\./" : `(\\.\\./){${n}}`);
  const src = (tail) => `^(@/|${ups(d)})${tail}`; // a path under src/, as an alias or as a relative path from this file
  const pattern = (regex, message) => ({ regex, message, caseSensitive: true, allowTypeImports: true });
  const patterns = [];
  if (client) {
    patterns.push(pattern(src("(api/config/|redux/config/apiClient)"), "only the api layer imports the HTTP client"));
  }
  if (api) {
    patterns.push(pattern(src("(api/(?!config/)|redux/api/)"), "call a service, not the api layer"));
  }
  if (ui) {
    const message = "components/ui imports no redux, services, api or domain components";
    patterns.push(pattern(src("((redux|services|api)/|components/(?!ui(/|$)))"), message));
    // a relative path that stops in components/ (one level above components/ui) and does not go back into ui
    patterns.push(pattern(`^${ups(d - 1)}(?!ui(/|$)|\\.)`, message));
  }
  return ["error", { paths: [...(hooks ? [HOOKS] : []), ...(toast ? [TOAST] : [])], patterns }];
};

// One block per folder depth for the files under `folder` (a path under src/), or for exactly the files matching `exact`.
const blocks = (flags, folder, exact) => {
  const start = folder ? folder.split("/").length : 0;
  const found = [];
  for (let d = start; d <= (exact ? start : MAX_DEPTH); d++) {
    const files = exact ? `src/${exact}.${EXT}` : `src/${folder ? folder + "/" : ""}${"*/".repeat(d - start)}*.${EXT}`;
    found.push({ files: [files], ignores: TESTS, rules: { "@typescript-eslint/no-restricted-imports": restrict(d, flags) } });
  }
  return found;
};

const ALL = { client: true, hooks: true, toast: true };
const ABOVE_SERVICES = { ...ALL, api: true };

export default [
  { files: [`src/**/*.${EXT}`], languageOptions: { parser: tseslint.parser }, plugins: { "@typescript-eslint": tseslint.plugin } },
  ...blocks(ALL, ""),
  ...["pages", "components", "hooks"].flatMap((folder) => blocks(ABOVE_SERVICES, folder)),
  ...blocks({ ...ABOVE_SERVICES, ui: true }, "components/ui"),
  // the api layer imports the HTTP client
  ...["api", "redux/api"].flatMap((folder) => blocks({ hooks: true, toast: true }, folder)),
  ...blocks({ hooks: true, toast: true }, "redux/config", "redux/config/apiClient*"),
  // the typed hooks wrap useDispatch / useSelector; the toast utils wrap toast()
  ...blocks({ client: true, toast: true }, "redux/config", "redux/config/CustomHooks*"),
  ...blocks({ client: true, hooks: true }, "utils/feedback"),
];

import { describe, expect, it } from "vitest";
import { parseDiff } from "./ParseUtils";

const DIFF = `diff --git a/src/a.py b/src/a.py
index 111..222 100644
--- a/src/a.py
+++ b/src/a.py
@@ -1,3 +1,3 @@ def f():
 keep
-old
+new
 tail
diff --git a/new.txt b/new.txt
new file mode 100644
index 000..333
--- /dev/null
+++ b/new.txt
@@ -0,0 +1 @@
+hello
\\ No newline at end of file
diff --git a/img.png b/img.png
Binary files a/img.png and b/img.png differ
`;

describe("parseDiff", () => {
  it("splits files and classifies lines", () => {
    const files = parseDiff(DIFF);

    expect(files.map((file) => file.path)).toEqual([
      "src/a.py",
      "new.txt",
      "img.png",
    ]);
    expect(files[0].lines).toEqual([
      { kind: "hunk", text: "@@ -1,3 +1,3 @@ def f():" },
      { kind: "ctx", text: "keep" },
      { kind: "del", text: "old" },
      { kind: "add", text: "new" },
      { kind: "ctx", text: "tail" },
    ]);
  });

  it("keeps new-file markers and no-newline notes, and flags binary files", () => {
    const files = parseDiff(DIFF);

    expect(files[1].lines.map((line) => line.kind)).toEqual([
      "note",
      "hunk",
      "add",
      "note",
    ]);
    expect(files[2].lines).toEqual([
      { kind: "note", text: "Binary files a/img.png and b/img.png differ" },
    ]);
  });

  it("returns nothing for an empty diff", () => {
    expect(parseDiff("")).toEqual([]);
  });
});

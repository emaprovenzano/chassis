import { describe, expect, it } from "vitest";
import type { TodoItem } from "@/globals/ts/types/DataInterfaces";
import {
  seeToProjectPath,
  todoPrompt,
  type ProjectLayout,
} from "./TodosService";

const layout: ProjectLayout = {
  name: "chassis",
  repos: ["demo-api", "demo-web"],
  metaPath: "demo-notes",
};

const item = (overrides: Partial<TodoItem> = {}): TodoItem => ({
  id: "access-simplify",
  priority: 2,
  text: "raw",
  title: "Simpler access",
  see: "",
  sessions: [],
  ...overrides,
});

describe("seeToProjectPath", () => {
  it("maps memory-relative references", () => {
    expect(seeToProjectPath("areas/f1-workbench.md#Now", layout)).toBe(
      "demo-notes/memory/areas/f1-workbench.md"
    );
    expect(seeToProjectPath("topics/ops.md", layout)).toBe(
      "demo-notes/memory/topics/ops.md"
    );
  });

  it("maps spec and knowledge references to the meta repo", () => {
    expect(seeToProjectPath("specs/S-00031.md", layout)).toBe(
      "demo-notes/specs/S-00031.md"
    );
    expect(seeToProjectPath("knowledge/architecture.md", layout)).toBe(
      "demo-notes/knowledge/architecture.md"
    );
  });

  it("keeps repo paths and ignores empty references", () => {
    expect(seeToProjectPath("demo-api/src/chassis/security.py", layout)).toBe(
      "demo-api/src/chassis/security.py"
    );
    expect(seeToProjectPath("", layout)).toBeNull();
    expect(seeToProjectPath("#Now", layout)).toBeNull();
  });
});

describe("seeToProjectPath with other layouts", () => {
  it("uses the meta path and repos the backend reports", () => {
    const single: ProjectLayout = {
      name: "shop",
      repos: ["."],
      metaPath: ".chassis/meta",
    };
    expect(seeToProjectPath("specs/S-00001.md", single)).toBe(
      ".chassis/meta/specs/S-00001.md"
    );
    expect(seeToProjectPath("areas/x.md", single)).toBe(
      ".chassis/meta/memory/areas/x.md"
    );
    expect(seeToProjectPath("src/app.py", single)).toBe("src/app.py");
    const multi: ProjectLayout = {
      name: "shop",
      repos: ["api", "web"],
      metaPath: "shop-notes",
    };
    expect(seeToProjectPath("api/src/a.py", multi)).toBe("api/src/a.py");
  });
});

describe("todoPrompt", () => {
  it("names the todo and adds the context file", () => {
    const text = todoPrompt(item({ see: "specs/S-00031.md" }), layout);
    expect(text).toBe(
      "Work on todo `access-simplify`: Simpler access\nContext: @demo-notes/specs/S-00031.md\n\n"
    );
  });

  it("has no context line without a reference", () => {
    expect(todoPrompt(item(), layout)).toBe(
      "Work on todo `access-simplify`: Simpler access\n\n"
    );
  });
});

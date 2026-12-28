import i18n from "@/libs/lang/i18n";
import type { InitStep } from "@/globals/ts/types/DataInterfaces";

const CONTEXT_WORDS: Record<string, string> = {
  "architecture.md": "project:addProjectModal.contextArchitecture",
  "data-schema.md": "project:addProjectModal.contextDataSchema",
  "design-system.md": "project:addProjectModal.contextDesignSystem",
  "product-rules.md": "project:addProjectModal.contextProductRules",
  "roadmap.md": "project:addProjectModal.contextRoadmap",
};

/** The folder's own name: the default name offered for a copy of a project. */
export function folderName(root: string): string {
  return root.split(/[\\/]/).filter(Boolean).pop() ?? root;
}

/**
 * What a plan step does, in words (the tree shows the path): the description alone for a plain
 * creation, the verb only when the step changes something that exists. Unknown paths keep the
 * raw note.
 */
export function describeStep(step: InitStep): string {
  const path = step.path;
  const t = (key: string) => i18n.t(key);
  const created = step.action === "create";
  const said = (key: string) =>
    created
      ? t(key)
      : `${t(key)} ${t("project:addProjectModal.inExistingFile")}`;
  if (path.endsWith(".mcp.json"))
    return said("project:addProjectModal.letsClaudeCodeUse");
  if (path.endsWith("opencode.json"))
    return said("project:addProjectModal.theSameForOpencode");
  if (path.endsWith("settings.json"))
    return said("project:addProjectModal.stopsAgentsFromEditing");
  if (path.endsWith("CLAUDE.md") || path.endsWith("AGENTS.md")) {
    return created
      ? t("project:addProjectModal.aMarkedBlockThat")
      : t("project:addProjectModal.addsAMarkedBlock");
  }
  if (path.endsWith("exclude"))
    return t("project:addProjectModal.keepsChassisFoldersOut");
  if (path.endsWith("instructions.md"))
    return t("project:addProjectModal.theWorkingRulesGenerated");
  if (path.endsWith("chassis.toml"))
    return said("project:addProjectModal.projectSettings");
  if (path.endsWith("memory/MEMORY.md"))
    return said("project:addProjectModal.memoryIndex");
  if (path.endsWith("memory/project.md"))
    return said("project:addProjectModal.projectFile");
  if (path.endsWith("memory/todo.md"))
    return said("project:addProjectModal.todoFile");
  if (path.endsWith(".chassis/.gitignore"))
    return said("project:addProjectModal.memoryIgnore");
  if (path.includes(".chassis/context/")) {
    return said(
      CONTEXT_WORDS[path.split("/").pop() ?? ""] ??
        "project:addProjectModal.contextOther"
    );
  }
  if (step.note === "git init") return t("project:addProjectModal.newGitRepo");
  if (step.note.includes("user memory"))
    return t("project:addProjectModal.yourPersonalMemoryOnce");
  if (step.note.includes("new git repo"))
    return t("project:addProjectModal.theProjectMemoryA");
  const verb =
    step.action === "create"
      ? "project:addProjectModal.creates"
      : step.action === "add"
        ? "project:addProjectModal.addsTo"
        : step.action === "move"
          ? "project:addProjectModal.moves"
          : step.action === "remove"
            ? "project:addProjectModal.removes"
            : "project:addProjectModal.changes";
  return `${t(verb)}${step.note ? ` (${step.note})` : ""}`;
}

const WRITES = ["create", "add", "move", "remove"];

export interface TreeNode {
  name: string;
  step?: InitStep;
  dir: boolean;
  /** A path outside the project folder (the user memory): listed after the project tree. */
  outside: boolean;
  children: Map<string, TreeNode>;
}

export function isDir(node: TreeNode): boolean {
  return node.dir || node.children.size > 0;
}

/** The plan's written paths (relative to the root) as a tree; folders before files. */
export function buildTree(steps: InitStep[]): TreeNode[] {
  const top = new Map<string, TreeNode>();
  for (const step of steps.filter((item) => WRITES.includes(item.action))) {
    const outside = step.path.startsWith("/");
    let level = top;
    let node: TreeNode | undefined;
    for (const name of outside
      ? [step.path]
      : step.path.split("/").filter(Boolean)) {
      node = level.get(name);
      if (!node) {
        node = { name, dir: false, outside, children: new Map() };
        level.set(name, node);
      }
      level = node.children;
    }
    if (node) {
      node.step = step;
      node.dir ||= /git (init|repo)/.test(step.note);
    }
  }
  const order = (nodes: Map<string, TreeNode>): TreeNode[] =>
    [...nodes.values()].sort(
      (a, b) =>
        Number(a.outside) - Number(b.outside) ||
        Number(isDir(b)) - Number(isDir(a)) ||
        a.name.localeCompare(b.name)
    );
  const sorted = (nodes: Map<string, TreeNode>): TreeNode[] => {
    const list = order(nodes);
    list.forEach((node) => {
      node.children = new Map(
        sorted(node.children).map((child) => [child.name, child])
      );
    });
    return list;
  };
  return sorted(top);
}

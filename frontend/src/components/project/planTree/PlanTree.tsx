import "./PlanTree.scss";
import { describeStep, isDir, type TreeNode } from "@/utils/InitPlanUtils";

interface PlanTreeProps {
  nodes: TreeNode[];
}

export default function PlanTree({ nodes }: PlanTreeProps) {
  return (
    <ul className="add-tree">
      {nodes.map((node) => (
        <li key={node.name}>
          <code className="mono">
            {node.name}
            {isDir(node) && !node.outside ? "/" : ""}
          </code>
          {node.step && (
            <span className="add-tree__note"> {describeStep(node.step)}</span>
          )}
          {node.children.size > 0 && (
            <PlanTree nodes={[...node.children.values()]} />
          )}
        </li>
      ))}
    </ul>
  );
}

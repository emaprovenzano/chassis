import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import UsageBlocks from "@/components/globals/usageBlocks/UsageBlocks";
import { useUsage } from "@/hooks/useUsage";

/** The Usage section of Settings: every figure, always visible. */
export default function UsagePanel({
  connections = [],
}: {
  connections?: ConnectionInfo[];
}) {
  return <UsageBlocks blocks={useUsage(connections)} />;
}

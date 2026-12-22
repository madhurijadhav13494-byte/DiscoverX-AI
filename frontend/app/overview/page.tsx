import { ModulePage } from "@/components/ModulePage";
import { OrchestrationPanel } from "@/components/OrchestrationPanel";
import { SystemStatusPanel } from "@/components/SystemStatusPanel";

export default function OverviewPage() {
  return (
    <ModulePage slug="overview">
      <SystemStatusPanel />
      <OrchestrationPanel />
    </ModulePage>
  );
}

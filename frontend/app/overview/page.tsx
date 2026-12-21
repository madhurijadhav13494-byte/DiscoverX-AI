import { ModulePage } from "@/components/ModulePage";
import { SystemStatusPanel } from "@/components/SystemStatusPanel";

export default function OverviewPage() {
  return (
    <ModulePage slug="overview">
      <SystemStatusPanel />
    </ModulePage>
  );
}

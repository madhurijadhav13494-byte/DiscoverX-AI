import { AnalyticsWorkspace } from "@/app/(app)/analytics/AnalyticsWorkspace";
import { ModulePage } from "@/components/ModulePage";

export default function AnalyticsPage() {
  return (
    <ModulePage slug="analytics">
      <AnalyticsWorkspace />
    </ModulePage>
  );
}

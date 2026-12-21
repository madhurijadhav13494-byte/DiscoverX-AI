import { ModulePage } from "@/components/ModulePage";
import { OperationsReadinessPanel } from "@/components/OperationsReadinessPanel";

export default function AdminPage() {
  return (
    <ModulePage slug="admin">
      <OperationsReadinessPanel />
    </ModulePage>
  );
}

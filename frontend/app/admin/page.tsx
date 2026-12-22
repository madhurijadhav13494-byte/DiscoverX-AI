import { AdminDashboardPanel } from "@/components/AdminDashboardPanel";
import { ModulePage } from "@/components/ModulePage";
import { OperationsReadinessPanel } from "@/components/OperationsReadinessPanel";

export default function AdminPage() {
  return (
    <ModulePage slug="admin">
      <div style={{ display: "flex", flexDirection: "column", gap: "24px" }}>
        <AdminDashboardPanel />
        <OperationsReadinessPanel />
      </div>
    </ModulePage>
  );
}

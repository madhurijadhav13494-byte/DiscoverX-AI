import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";
import { ModulePage } from "@/components/ModulePage";

export default function RegisterPage() {
  return (
    <ModulePage slug="settings">
      <AccountWorkspacePanel initialAuthTab="register" />
    </ModulePage>
  );
}

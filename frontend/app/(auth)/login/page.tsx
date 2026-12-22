import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";
import { ModulePage } from "@/components/ModulePage";

export default function LoginPage() {
  return (
    <ModulePage slug="settings">
      <AccountWorkspacePanel initialAuthTab="login" />
    </ModulePage>
  );
}

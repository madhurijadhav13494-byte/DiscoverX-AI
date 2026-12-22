import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";
import { ModulePage } from "@/components/ModulePage";

export default function ResetPasswordPage() {
  return (
    <ModulePage slug="settings">
      <AccountWorkspacePanel initialAuthTab="reset" />
    </ModulePage>
  );
}

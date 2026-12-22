import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";
import { ModulePage } from "@/components/ModulePage";

export default function VerifyEmailPage() {
  return (
    <ModulePage slug="settings">
      <AccountWorkspacePanel initialAuthTab="verify" />
    </ModulePage>
  );
}

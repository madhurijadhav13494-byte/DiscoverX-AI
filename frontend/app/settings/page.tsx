import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";
import { ModulePage } from "@/components/ModulePage";

export default function SettingsPage() {
  return (
    <ModulePage slug="settings">
      <AccountWorkspacePanel />
    </ModulePage>
  );
}

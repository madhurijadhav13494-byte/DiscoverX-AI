import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";
import { ModulePage } from "@/components/ModulePage";

export default function WorkspaceSettingsPage() {
  return (
    <ModulePage slug="settings">
      <AccountWorkspacePanel initialSection="workspace" />
    </ModulePage>
  );
}

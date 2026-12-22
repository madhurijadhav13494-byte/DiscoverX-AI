import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";
import { ModulePage } from "@/components/ModulePage";

export default function ProfileSettingsPage() {
  return (
    <ModulePage slug="settings">
      <AccountWorkspacePanel initialSection="profile" />
    </ModulePage>
  );
}

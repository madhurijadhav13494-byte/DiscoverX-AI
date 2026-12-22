import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";
import { ModulePage } from "@/components/ModulePage";

export default function MembersSettingsPage() {
  return (
    <ModulePage slug="settings">
      <AccountWorkspacePanel initialSection="members" />
    </ModulePage>
  );
}

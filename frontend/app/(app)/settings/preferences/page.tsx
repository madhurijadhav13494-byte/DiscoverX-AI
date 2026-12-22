import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";
import { ModulePage } from "@/components/ModulePage";

export default function PreferencesSettingsPage() {
  return (
    <ModulePage slug="settings">
      <AccountWorkspacePanel initialSection="preferences" />
    </ModulePage>
  );
}

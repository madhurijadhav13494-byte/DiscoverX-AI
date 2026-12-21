import { ModulePage } from "@/components/ModulePage";
import { SocialAccountsPanel } from "@/components/SocialAccountsPanel";
import { SourceRegistryPanel } from "@/components/SourceRegistryPanel";

export default function IntegrationsPage() {
  return (
    <ModulePage slug="integrations">
      <SourceRegistryPanel />
      <SocialAccountsPanel />
    </ModulePage>
  );
}

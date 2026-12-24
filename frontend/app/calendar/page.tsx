import { CalendarWorkspace } from "@/app/(app)/calendar/CalendarWorkspace";
import { ModulePage } from "@/components/ModulePage";

export default function CalendarPage() {
  return (
    <ModulePage slug="calendar">
      <CalendarWorkspace />
    </ModulePage>
  );
}

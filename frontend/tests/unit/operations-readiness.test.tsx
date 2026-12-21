import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { OperationsReadinessPanel } from "@/components/OperationsReadinessPanel";

describe("OperationsReadinessPanel", () => {
  it("renders test harness, deployment pipeline, and backup retention cards", () => {
    render(<OperationsReadinessPanel />);

    expect(screen.getByTestId("operations-readiness-panel")).toBeTruthy();
    expect(screen.getByTestId("ops-card-test-harness").textContent).toContain("Test Harness");
    expect(screen.getByTestId("ops-card-deploy-pipeline").textContent).toContain("Deployment Pipeline");
    expect(screen.getByTestId("ops-card-database-backups").textContent).toContain("Database Backups & Retention");
  });
});

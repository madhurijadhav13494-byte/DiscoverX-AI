import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";

describe("AccountWorkspacePanel", () => {
  it("renders auth portal tabs and switches between login, register, verify, and reset", () => {
    render(<AccountWorkspacePanel />);

    expect(screen.getByTestId("account-workspace-panel")).toBeTruthy();
    expect(screen.getByTestId("login-form")).toBeTruthy();

    fireEvent.click(screen.getByTestId("auth-tab-register"));
    expect(screen.getByTestId("register-form")).toBeTruthy();

    fireEvent.click(screen.getByTestId("auth-tab-verify"));
    expect(screen.getByTestId("verify-form")).toBeTruthy();

    fireEvent.click(screen.getByTestId("auth-tab-reset"));
    expect(screen.getByTestId("reset-request-form")).toBeTruthy();
    expect(screen.getByTestId("reset-confirm-form")).toBeTruthy();
  });
});

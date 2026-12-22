import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccountWorkspacePanel } from "@/components/AccountWorkspacePanel";

describe("AccountWorkspacePanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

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

  it("renders subscription and account deletion sections when authenticated", async () => {
    const store = new Map<string, string>([["discoverx_access_token", "test-jwt"]]);
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => {
        store.set(key, value);
      },
      removeItem: (key: string) => {
        store.delete(key);
      },
      clear: () => {
        store.clear();
      },
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/identity/me")) {
        return new Response(
          JSON.stringify({
            user_id: "u1",
            email: "creator@discoverx.ai",
            full_name: "Creator",
            is_verified: true,
            bio: "",
            timezone: "UTC",
            preferences: {},
            session_id: "s1",
            workspace_id: "w1",
            role: "owner",
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/v1/identity/workspaces")) {
        return new Response(
          JSON.stringify([
            {
              id: "w1",
              name: "Creator Workspace",
              slug: "creator-workspace",
              owner_id: "u1",
              role: "owner",
              is_active: true,
              subscription_plan: "free",
              subscription_status: "active",
              entitled_features: ["discovery_basic", "scripts_basic", "data_export"],
            },
          ]),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/v1/identity/sessions")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.endsWith("/api/v1/identity/workspaces/w1/members")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.endsWith("/api/v1/identity/workspaces/w1/subscription")) {
        return new Response(
          JSON.stringify({
            workspace_id: "w1",
            plan: "free",
            status: "active",
            max_members: 2,
            entitled_features: ["discovery_basic", "scripts_basic", "data_export"],
          }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<AccountWorkspacePanel />);

    await waitFor(() => {
      expect(screen.getByTestId("authenticated-account-view")).toBeTruthy();
    });
    expect(screen.getByTestId("subscription-section")).toBeTruthy();
    expect(screen.getByTestId("entitled-features-list").textContent).toContain("free");
    expect(screen.getByTestId("account-deletion-section")).toBeTruthy();
    expect(screen.getByTestId("export-data-button")).toBeTruthy();
    expect(screen.getByTestId("request-delete-account-button")).toBeTruthy();
    expect(screen.getByTestId("settings-section-link-profile")).toBeTruthy();
    expect(screen.getByTestId("settings-section-link-workspace")).toBeTruthy();
    expect(screen.getByTestId("settings-section-link-members")).toBeTruthy();
    expect(screen.getByTestId("settings-section-link-preferences")).toBeTruthy();
  });

  it("supports initialAuthTab prop for standalone auth routes", () => {
    render(<AccountWorkspacePanel initialAuthTab="register" />);
    expect(screen.getByTestId("register-form")).toBeTruthy();
  });
});

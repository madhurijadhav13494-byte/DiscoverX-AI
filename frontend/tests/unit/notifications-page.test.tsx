import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NotificationsView } from "@/app/(app)/notifications/NotificationsView";

describe("NotificationsView", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => store.set(k, v),
      removeItem: (k: string) => store.delete(k),
      clear: () => store.clear(),
    });
  });

  it("renders notifications, channel rules, filters unread, and marks all read", async () => {
    localStorage.setItem("discoverx_access_token", "test-jwt-token");

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/v1/notifications/channels")) {
        return new Response(
          JSON.stringify([
            {
              event_type: "script_completed",
              channel: "in_app",
              description: "Script generation completed in Script Studio",
            },
          ]),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/notifications/read-all") && init?.method === "POST") {
        return new Response(JSON.stringify({ updated_count: 1 }), { status: 200 });
      }
      if (url.includes("/api/v1/notifications?limit=50&unread_only=true")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "notif-unread",
                workspace_id: "ws-1",
                user_id: "user-1",
                event_type: "script_completed",
                channel: "in_app",
                title: "Script ready: Launch Hook",
                message: "Script 'Launch Hook' has been generated.",
                action_url: "/scripts",
                is_read: false,
                read_at: null,
                email_dispatched: false,
                created_at: "2026-12-24T10:00:00Z",
              },
            ],
            unread_count: 1,
            total: 2,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/notifications?limit=50")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "notif-unread",
                workspace_id: "ws-1",
                user_id: "user-1",
                event_type: "script_completed",
                channel: "in_app",
                title: "Script ready: Launch Hook",
                message: "Script 'Launch Hook' has been generated.",
                action_url: "/scripts",
                is_read: false,
                read_at: null,
                email_dispatched: false,
                created_at: "2026-12-24T10:00:00Z",
              },
              {
                id: "notif-read",
                workspace_id: "ws-1",
                user_id: "user-1",
                event_type: "welcome",
                channel: "both",
                title: "Welcome to DiscoverX AI!",
                message: "Your account is verified.",
                action_url: "/overview",
                is_read: true,
                read_at: "2026-12-24T09:00:00Z",
                email_dispatched: true,
                created_at: "2026-12-24T08:00:00Z",
              },
            ],
            unread_count: 1,
            total: 2,
          }),
          { status: 200 }
        );
      }
      return new Response("{}", { status: 404 });
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<NotificationsView />);

    await waitFor(() => {
      expect(screen.getByTestId("notifications-page")).toBeTruthy();
      expect(screen.getByText("Script ready: Launch Hook")).toBeTruthy();
      expect(screen.getByText("Welcome to DiscoverX AI!")).toBeTruthy();
      expect(screen.getByText("script_completed")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("notifications-filter-unread"));

    await waitFor(() => {
      expect(screen.queryByText("Welcome to DiscoverX AI!")).toBeNull();
      expect(screen.getByText("Script ready: Launch Hook")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("notifications-mark-all-read"));

    await waitFor(() => {
      expect(screen.getByTestId("notifications-empty")).toBeTruthy();
    });
  });
});

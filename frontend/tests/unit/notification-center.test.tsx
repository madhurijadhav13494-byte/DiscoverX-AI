import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NotificationCenter } from "@/components/NotificationCenter";

describe("NotificationCenter", () => {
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

  it("renders unread badge, loads notifications, and marks items as read", async () => {
    localStorage.setItem("discoverx_access_token", "test-jwt-token");

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/v1/notifications?limit=20")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "notif-1",
                workspace_id: "ws-1",
                user_id: "user-1",
                event_type: "research_completed",
                channel: "both",
                title: "Research completed: AI Agents",
                message: "Your AI deep research report is ready.",
                action_url: "/research",
                is_read: false,
                read_at: null,
                email_dispatched: true,
                created_at: "2026-12-22T10:00:00Z",
              },
            ],
            unread_count: 1,
            total: 1,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/notifications/notif-1/read") && init?.method === "POST") {
        return new Response(JSON.stringify({ id: "notif-1", is_read: true }), { status: 200 });
      }
      return new Response("{}", { status: 404 });
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<NotificationCenter />);

    await waitFor(() => {
      expect(screen.getByTestId("notification-unread-badge").textContent).toBe("1");
    });

    fireEvent.click(screen.getByTestId("notification-bell-button"));

    await waitFor(() => {
      expect(screen.getByTestId("notification-panel")).toBeTruthy();
      expect(screen.getByText("Research completed: AI Agents")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("notification-read-notif-1"));

    await waitFor(() => {
      expect(screen.getByTestId("notification-unread-badge").textContent).toBe("0");
    });
  });
});

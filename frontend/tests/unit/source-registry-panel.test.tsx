import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SourceRegistryPanel } from "@/components/SourceRegistryPanel";

describe("SourceRegistryPanel", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("shows sign-in guidance when no token is stored", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => null,
      setItem: () => undefined,
      removeItem: () => undefined,
    });

    render(<SourceRegistryPanel />);
    expect(screen.getByTestId("source-registry-panel")).toBeTruthy();
    expect(screen.getByTestId("source-auth-required")).toBeTruthy();
  });

  it("loads sources and normalized articles when authenticated and creates a source", async () => {
    vi.stubGlobal("localStorage", {
      getItem: () => "test-jwt",
      setItem: () => undefined,
      removeItem: () => undefined,
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url === "/api/v1/sources" && method === "GET") {
        return new Response(
          JSON.stringify([
            {
              id: "src-1",
              name: "Tech Dispatch",
              connector_type: "rss",
              endpoint_url: "https://example.com/rss.xml",
              poll_interval_seconds: 900,
              poll_schedule: "*/15 * * * *",
              is_active: true,
              last_test_status: "ok",
              last_polled_at: null,
              last_error: null,
            },
          ]),
          { status: 200 }
        );
      }
      if (url === "/api/v1/sources/articles") {
        return new Response(
          JSON.stringify([
            {
              id: "art-1",
              source_id: "src-1",
              canonical_url: "https://example.com/post-1",
              title: "Normalized Post",
              publisher: "Tech Dispatch",
              published_at: null,
              is_duplicate: false,
              duplicate_of_id: null,
              duplicate_match_type: null,
              duplicate_score: null,
            },
          ]),
          { status: 200 }
        );
      }
      if (url === "/api/v1/sources" && method === "POST") {
        return new Response(JSON.stringify({ id: "src-2" }), { status: 201 });
      }
      return new Response("{}", { status: 200 });
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<SourceRegistryPanel />);

    await waitFor(() => {
      expect(screen.getByTestId("source-row-src-1")).toBeTruthy();
      expect(screen.getByText(/Normalized Post/)).toBeTruthy();
    });

    fireEvent.change(screen.getByPlaceholderText("Source name"), {
      target: { value: "New Atom Feed" },
    });
    fireEvent.change(screen.getByPlaceholderText("https://example.com/feed.xml"), {
      target: { value: "https://example.com/atom.xml" },
    });
    fireEvent.submit(screen.getByTestId("create-source-form"));

    await waitFor(() => {
      expect(screen.getByTestId("source-status-message")).toBeTruthy();
    });
  });

  it("displays source health, ingestion history, and clustered discovery events", async () => {
    vi.stubGlobal("localStorage", {
      getItem: () => "test-jwt",
      setItem: () => undefined,
      removeItem: () => undefined,
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/v1/sources") {
        return new Response(
          JSON.stringify([
            {
              id: "src-1",
              name: "OpenAI News",
              connector_type: "rss",
              endpoint_url: "https://openai.com/news/rss.xml",
              poll_interval_seconds: 900,
              poll_schedule: "*/15 * * * *",
              is_active: true,
              last_test_status: "ok",
              last_polled_at: null,
              last_error: "503 upstream",
              source_identity: "openai",
              verification_status: "official",
              health_status: "degraded",
            },
          ]),
          { status: 200 }
        );
      }
      if (url === "/api/v1/sources/articles") {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/v1/sources/events") {
        return new Response(
          JSON.stringify([
            {
              id: "ev-1",
              title: "Agentic SDK Launch",
              summary: "OpenAI released an SDK.",
              categories: ["Agentic AI", "AI"],
              entities: ["OpenAI"],
              earliest_published_at: null,
              latest_published_at: null,
              source_count: 1,
              article_count: 1,
              attributions: [
                {
                  id: "attr-1",
                  article_id: "art-1",
                  source_id: "src-1",
                  source_url: "https://openai.com/index/sdk",
                  publisher: "OpenAI News",
                  published_at: null,
                  source_identity: "openai",
                  verification_status: "official",
                  match_type: "primary",
                  match_score: 1.0,
                },
              ],
            },
          ]),
          { status: 200 }
        );
      }
      if (url === "/api/v1/sources/src-1/health") {
        return new Response(
          JSON.stringify({
            source_id: "src-1",
            name: "OpenAI News",
            is_active: true,
            source_identity: "openai",
            verification_status: "official",
            health_status: "degraded",
            retry_status: "scheduled",
            consecutive_failures: 1,
            total_failures: 1,
            retry_count: 1,
            max_retries: 3,
            next_retry_at: null,
            last_error: "503 upstream",
            recent_runs: [
              {
                id: "run-1",
                source_id: "src-1",
                idempotency_key: "k1",
                status: "failed",
                outcome: "failed",
                retry_count: 0,
                fetched_count: 0,
                new_count: 0,
                duplicate_count: 0,
                error_message: "503 upstream",
                started_at: "2026-12-21T10:00:00Z",
                completed_at: "2026-12-21T10:00:01Z",
              },
            ],
          }),
          { status: 200 }
        );
      }
      return new Response("{}", { status: 200 });
    });

    vi.stubGlobal("fetch", fetchMock);
    render(<SourceRegistryPanel />);

    await waitFor(() => {
      expect(screen.getByTestId("discovery-event-ev-1")).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: "Health & History" }));

    await waitFor(() => {
      expect(screen.getByTestId("source-health-panel")).toBeTruthy();
      expect(screen.getByTestId("source-health-last-error").textContent).toContain("503 upstream");
      expect(screen.getByTestId("ingestion-history-list").textContent).toContain(
        "Outcome: failed"
      );
    });
  });
});

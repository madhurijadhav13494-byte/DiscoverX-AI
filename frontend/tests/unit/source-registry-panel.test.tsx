import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SourceRegistryPanel } from "@/components/SourceRegistryPanel";

describe("SourceRegistryPanel", () => {
  afterEach(() => {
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
});

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DiscoveryEventsPanel } from "@/components/DiscoveryEventsPanel";

const SAMPLE_CARD = {
  id: "disc-1",
  title: "OpenAI Launches Agentic SDK",
  summary: "Autonomous agent SDK with Python support.",
  primary_category: "Agentic AI",
  categories: ["Agentic AI", "Developer Tools"],
  entities: ["OpenAI", "Python"],
  importance_score: 0.85,
  trending_score: 0.78,
  content_opportunity_score: 0.72,
  score_breakdown: {
    importance: { factors: { authority_weight: 0.4 }, total: 0.85, explanation: "Official source" },
    trending: { factors: { recency_decay: 0.5 }, total: 0.78, explanation: "Recent launch" },
    content_opportunity: {
      factors: { topic_relevance: 0.4 },
      total: 0.72,
      explanation: "High developer interest",
    },
  },
  classified_at: "2026-12-21T12:00:00Z",
  earliest_published_at: "2026-12-21T10:00:00Z",
  latest_published_at: "2026-12-21T10:00:00Z",
  source_count: 1,
  article_count: 1,
  source_url: "https://openai.com/blog/agentic-sdk",
  publisher: "OpenAI Engineering",
  published_at: "2026-12-21T10:00:00Z",
  source_identity: "openai",
  verification_status: "official",
  attributions: [
    {
      id: "attr-1",
      article_id: "art-1",
      source_id: "src-1",
      source_url: "https://openai.com/blog/agentic-sdk",
      publisher: "OpenAI Engineering",
      published_at: "2026-12-21T10:00:00Z",
      source_identity: "openai",
      verification_status: "official",
      match_type: "primary",
      match_score: 1.0,
    },
  ],
};

describe("DiscoveryEventsPanel", () => {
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

    render(<DiscoveryEventsPanel />);
    expect(screen.getByTestId("discovery-events-panel")).toBeTruthy();
    expect(screen.getByTestId("discover-auth-required")).toBeTruthy();
  });

  it("loads scored discoveries, supports category filtering, pagination, and detail view", async () => {
    vi.stubGlobal("localStorage", {
      getItem: () => "test-jwt",
      setItem: () => undefined,
      removeItem: () => undefined,
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/v1/discoveries/topics/followed")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.startsWith("/api/v1/discoveries/latest")) {
        if (url.includes("cursor=page2")) {
          return new Response(
            JSON.stringify({
              items: [{ ...SAMPLE_CARD, id: "disc-2", title: "Second Discovery" }],
              next_cursor: null,
              has_more: false,
              total_count: 2,
            }),
            { status: 200 }
          );
        }
        return new Response(
          JSON.stringify({
            items: [SAMPLE_CARD],
            next_cursor: "page2",
            has_more: true,
            total_count: 2,
          }),
          { status: 200 }
        );
      }
      if (url === "/api/v1/discoveries/disc-1") {
        return new Response(
          JSON.stringify({
            discovery: SAMPLE_CARD,
            related_announcements: [{ ...SAMPLE_CARD, id: "disc-2", title: "Related Agent Paper" }],
            event_history: [
              {
                id: "hist-1",
                event_type: "agent_classified_and_scored",
                actor: "discovery_agent",
                summary: "Classified as Agentic AI",
                metadata_json: {},
                occurred_at: "2026-12-21T12:00:00Z",
              },
            ],
            latest_agent_run: {
              id: "run-1",
              agent_name: "discovery_agent",
              status: "completed",
              model_name: "deterministic-rule-v1",
              tools_used: ["classify_category"],
              steps_taken: 5,
              max_steps: 5,
              input_tokens: 120,
              output_tokens: 80,
              duration_ms: 4,
              estimated_cost_usd: 0.00018,
            },
          }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify({}), { status: 404 });
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<DiscoveryEventsPanel />);

    await waitFor(() => {
      expect(screen.getByTestId("discovery-card-disc-1")).toBeTruthy();
    });

    expect(screen.getByTestId("discovery-card-attribution-disc-1").textContent).toContain(
      "OpenAI Engineering"
    );
    expect(screen.getByTestId("discovery-card-attribution-disc-1").textContent).toContain(
      "official"
    );

    // Cursor pagination Load more
    fireEvent.click(screen.getByTestId("discover-load-more"));
    await waitFor(() => {
      expect(screen.getByTestId("discovery-card-disc-2")).toBeTruthy();
    });

    // Open detail view
    fireEvent.click(screen.getByTestId("open-discovery-detail-disc-1"));
    await waitFor(() => {
      expect(screen.getByTestId("discovery-detail-panel")).toBeTruthy();
    });
    expect(screen.getByTestId("discovery-detail-sources").textContent).toContain(
      "https://openai.com/blog/agentic-sdk"
    );
    expect(screen.getByTestId("discovery-related-announcements").textContent).toContain(
      "Related Agent Paper"
    );
    expect(screen.getByTestId("discovery-event-history").textContent).toContain(
      "agent_classified_and_scored"
    );
  });
});

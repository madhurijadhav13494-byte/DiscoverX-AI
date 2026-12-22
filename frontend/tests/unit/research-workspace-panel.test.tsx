import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ResearchWorkspacePanel } from "@/components/ResearchWorkspacePanel";

describe("ResearchWorkspacePanel", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("prompts for sign-in when no access token is stored", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => null,
      setItem: () => undefined,
      removeItem: () => undefined,
    });
    render(<ResearchWorkspacePanel />);
    expect(screen.getByTestId("research-auth-required")).toBeTruthy();
  });

  it("renders jobs, observability metrics, and structured report claims when authenticated", async () => {
    vi.stubGlobal("localStorage", {
      getItem: () => "test-jwt",
      setItem: () => undefined,
      removeItem: () => undefined,
    });

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/api/v1/discoveries")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "disc-1",
                title: "VectorDB 2.0 Release",
                primary_category: "AI",
                importance_score: 88.5,
              },
            ],
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/v1/research?limit=25")) {
        return new Response(
          JSON.stringify([
            {
              id: "job-1",
              workspace_id: "ws-1",
              discovery_event_id: "disc-1",
              parent_job_id: null,
              agent_run_id: "run-1",
              status: "completed",
              focus_prompt: null,
              model_name: "research-verifier-v1",
              tools_used: ["retrieve_original_announcement", "cross_check_facts"],
              max_steps: 7,
              steps_taken: 7,
              max_tokens: 8192,
              input_tokens: 120,
              output_tokens: 240,
              total_tokens: 360,
              estimated_cost_usd: 0.00162,
              duration_ms: 42,
              error_message: null,
              created_at: "2026-12-21T10:00:00Z",
              started_at: "2026-12-21T10:00:01Z",
              completed_at: "2026-12-21T10:00:02Z",
              report_id: "rep-1",
            },
          ]),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/v1/research/job-1/report")) {
        return new Response(
          JSON.stringify({
            id: "rep-1",
            workspace_id: "ws-1",
            research_job_id: "job-1",
            discovery_event_id: "disc-1",
            title: "Research Report: VectorDB 2.0 Release",
            overview: "Verified research brief.",
            what_happened: "VectorDB 2.0 launched.",
            why_it_matters: "Improves retrieval latency.",
            how_it_works: "Hybrid HNSW indexing.",
            architecture: null,
            features: ["Hybrid search"],
            advantages: ["Low latency"],
            limitations: ["Architecture not disclosed"],
            use_cases: ["RAG pipelines"],
            comparisons: [],
            developer_opportunities: ["Build connectors"],
            sources: [
              {
                title: "VectorDB 2.0 Release",
                url: "https://example.com/vectordb",
                publisher: "Example Blog",
                published_at: "2026-12-21T10:00:00Z",
                source_type: "primary_announcement",
                verification_status: "verified",
              },
            ],
            claims: [
              {
                id: "claim-1",
                section: "what_happened",
                statement: "VectorDB 2.0 launched.",
                claim_type: "verified_fact",
                verification_status: "verified",
                citations: [],
                confidence_note: "Backed by primary source.",
              },
              {
                id: "claim-2",
                section: "unverified_claims",
                statement: "Benchmarks not independently verified.",
                claim_type: "uncertain",
                verification_status: "unverified",
                citations: [],
                confidence_note: "Single source only.",
              },
            ],
            unverified_claims: [
              {
                id: "claim-2",
                section: "unverified_claims",
                statement: "Benchmarks not independently verified.",
                claim_type: "uncertain",
                verification_status: "unverified",
                citations: [],
                confidence_note: "Single source only.",
              },
            ],
            created_at: "2026-12-21T10:00:02Z",
            updated_at: "2026-12-21T10:00:02Z",
          }),
          { status: 200 }
        );
      }
      return new Response("{}", { status: 404 });
    });

    render(<ResearchWorkspacePanel />);

    await waitFor(() => {
      expect(screen.getByTestId("research-report-view")).toBeTruthy();
    });
    expect(screen.getByTestId("research-studio-three-column")).toBeTruthy();
    expect(screen.getByTestId("research-studio-col-jobs")).toBeTruthy();
    expect(screen.getByTestId("research-studio-col-report")).toBeTruthy();
    expect(screen.getByTestId("research-studio-col-citations")).toBeTruthy();
    expect(screen.getByTestId("research-approval-status").textContent).toContain("pending");
    expect(screen.getByTestId("research-approve-btn")).toBeTruthy();
    expect(screen.getByTestId("research-observability-card")).toBeTruthy();
    expect(screen.getByTestId("research-sources-list")).toBeTruthy();
    expect(screen.getByTestId("research-job-status-job-1").textContent).toContain("completed");
    expect(screen.getByTestId("research-claim-verified_fact")).toBeTruthy();
    expect(screen.getByTestId("research-claim-uncertain")).toBeTruthy();
    expect(screen.getByTestId("research-unverified-claims")).toBeTruthy();
    expect(screen.getByTestId("research-followup-form")).toBeTruthy();
    expect(fetchMock).toHaveBeenCalled();
  });
});

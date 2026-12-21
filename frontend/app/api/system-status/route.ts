import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

export async function GET() {
  const apiBase = (
    process.env.API_INTERNAL_URL ||
    process.env.NEXT_PUBLIC_API_URL ||
    "http://127.0.0.1:8000"
  ).replace(/\/$/, "");

  try {
    const res = await fetch(`${apiBase}/system/status`, {
      cache: "no-store",
      signal: AbortSignal.timeout(4000),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch {
    return NextResponse.json(
      {
        status: "degraded",
        service: "DiscoverX AI",
        environment: "unknown",
        checks: {
          postgres: "unavailable",
          redis: "unavailable",
          minio: "unavailable",
        },
        database: {
          alembic_revision: null,
          alembic_head: null,
          migration_current: false,
        },
      },
      { status: 503 }
    );
  }
}

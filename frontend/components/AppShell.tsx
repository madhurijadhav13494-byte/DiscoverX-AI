"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { NotificationCenter } from "@/components/NotificationCenter";
import { MODULES } from "@/lib/modules";
import { theme } from "@/styles/theme";

interface AppShellProps {
  children: ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const pathname = usePathname();

  return (
    <div
      style={{
        display: "flex",
        minHeight: "100vh",
        backgroundColor: theme.colors.background,
        color: theme.colors.text,
        fontFamily: theme.typography.bodyFont,
      }}
    >
      <aside
        data-testid="sidebar-nav"
        aria-label="Primary navigation"
        style={{
          width: theme.spacing.sidebarWidth,
          flexShrink: 0,
          borderRight: `1px solid ${theme.colors.border}`,
          backgroundColor: theme.colors.surface,
          padding: "24px 16px",
          display: "flex",
          flexDirection: "column",
          gap: "24px",
        }}
      >
        <div style={{ padding: "0 8px" }}>
          <Link
            href="/overview"
            style={{
              textDecoration: "none",
              color: theme.colors.primary,
              fontFamily: theme.typography.headingFont,
              fontSize: "1.25rem",
              fontWeight: 700,
              letterSpacing: "-0.02em",
            }}
          >
            DiscoverX AI
          </Link>
        </div>

        <NotificationCenter />

        <nav style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
          {MODULES.map((mod) => {
            const href = `/${mod.slug}`;
            const isActive = pathname === href || pathname.startsWith(`${href}/`);

            return (
              <Link
                key={mod.slug}
                href={href}
                data-testid={`nav-link-${mod.slug}`}
                aria-current={isActive ? "page" : undefined}
                style={{
                  display: "block",
                  padding: "8px 12px",
                  borderRadius: theme.radii.md,
                  textDecoration: "none",
                  fontSize: "0.925rem",
                  fontWeight: isActive ? 600 : 500,
                  color: isActive ? theme.colors.surface : theme.colors.text,
                  backgroundColor: isActive ? theme.colors.primary : "transparent",
                  borderLeft: isActive
                    ? `3px solid ${theme.colors.accent}`
                    : "3px solid transparent",
                  transition: "background-color 120ms ease, color 120ms ease",
                }}
              >
                {mod.label}
              </Link>
            );
          })}
        </nav>
      </aside>

      <main
        style={{
          flex: 1,
          minWidth: 0,
          padding: theme.spacing.contentPadding,
        }}
      >
        {children}
      </main>
    </div>
  );
}

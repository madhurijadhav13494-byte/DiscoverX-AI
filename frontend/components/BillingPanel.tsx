"use client";

import { useCallback, useEffect, useState } from "react";
import { theme } from "@/styles/theme";

const TOKEN_STORAGE_KEY = "discoverx_access_token";

type PlanId = "free" | "creator" | "pro" | "agency";
type BillingInterval = "monthly" | "annual";
type RecoveryAction = "retry_payment" | "update_payment_method" | "downgrade_to_free";

interface BillingPlan {
  id: PlanId;
  name: string;
  description: string;
  monthly_price_cents: number;
  annual_price_cents: number;
  monthly_credit_limit: number;
  max_members: number;
  features: string[];
}

interface BillingNotification {
  id: string;
  notification_type: string;
  severity: string;
  title: string;
  message: string;
  recovery_options: RecoveryAction[];
  is_resolved: boolean;
  created_at: string;
}

interface BillingSubscription {
  id: string;
  workspace_id: string;
  plan_id: PlanId;
  plan_name: string;
  billing_interval: BillingInterval;
  status: string;
  monthly_credit_limit: number;
  credits_used: number;
  credits_remaining: number;
  current_period_start: string;
  current_period_end: string;
  payment_method_last4: string | null;
  cancel_at_period_end: boolean;
  active_notifications: BillingNotification[];
}

interface BillingInvoice {
  id: string;
  invoice_number: string;
  plan_id: string;
  billing_interval: string;
  amount_cents: number;
  currency: string;
  status: string;
  issued_at: string;
  paid_at: string | null;
  failure_reason: string | null;
}

interface BillingUsageRecord {
  id: string;
  operation_type: string;
  resource_id: string | null;
  model_name: string | null;
  input_tokens: number;
  output_tokens: number;
  credits_charged: number;
  estimated_cost_usd: number;
  created_at: string;
}

interface BillingUsageSummary {
  workspace_id: string;
  plan_id: string;
  status: string;
  monthly_credit_limit: number;
  credits_used: number;
  credits_remaining: number;
  total_estimated_cost_usd: number;
  period_start: string;
  period_end: string;
  records: BillingUsageRecord[];
}

function formatCents(cents: number): string {
  return `$${(cents / 100).toFixed(2)}`;
}

export function BillingPanel() {
  const [token, setToken] = useState<string | null>(null);
  const [plans, setPlans] = useState<BillingPlan[]>([]);
  const [interval, setBillingInterval] = useState<BillingInterval>("monthly");
  const [subscription, setSubscription] = useState<BillingSubscription | null>(null);
  const [invoices, setInvoices] = useState<BillingInvoice[]>([]);
  const [usage, setUsage] = useState<BillingUsageSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [busyPlan, setBusyPlan] = useState<string | null>(null);
  const [recovering, setRecovering] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      setToken(window.localStorage.getItem(TOKEN_STORAGE_KEY));
    }
  }, []);

  const loadPlans = useCallback(async () => {
    try {
      const res = await fetch("/api/v1/billing/plans");
      if (res.ok) {
        const data = (await res.json()) as BillingPlan[];
        setPlans(data);
      }
    } catch {
      // ignore initial plan load failure; handled on retry
    }
  }, []);

  const loadWorkspaceBilling = useCallback(async () => {
    if (!token) {
      setSubscription(null);
      setInvoices([]);
      setUsage(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const [subRes, invRes, usgRes] = await Promise.all([
        fetch("/api/v1/billing/subscription", { headers }),
        fetch("/api/v1/billing/invoices", { headers }),
        fetch("/api/v1/billing/usage", { headers }),
      ]);
      if (!subRes.ok || !invRes.ok || !usgRes.ok) {
        throw new Error("Failed to load workspace billing details");
      }
      const [subJson, invJson, usgJson] = await Promise.all([
        subRes.json() as Promise<BillingSubscription>,
        invRes.json() as Promise<BillingInvoice[]>,
        usgRes.json() as Promise<BillingUsageSummary>,
      ]);
      setSubscription(subJson);
      setInvoices(invJson);
      setUsage(usgJson);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load billing");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadPlans();
  }, [loadPlans]);

  useEffect(() => {
    void loadWorkspaceBilling();
  }, [loadWorkspaceBilling]);

  const handleSelectPlan = async (planId: PlanId) => {
    if (!token) {
      setError("Sign in on the Overview or Settings page to manage your subscription.");
      return;
    }
    setBusyPlan(planId);
    setError(null);
    setMessage(null);
    try {
      const isUpgrade = Boolean(subscription && subscription.plan_id !== "free");
      const endpoint = isUpgrade ? "/api/v1/billing/upgrade" : "/api/v1/billing/checkout";
      const res = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          plan_id: planId,
          billing_interval: interval,
        }),
      });
      if (!res.ok) {
        const errBody = (await res.json().catch(() => null)) as {
          error?: { message?: string };
        } | null;
        throw new Error(errBody?.error?.message ?? "Subscription update failed");
      }
      setMessage(`Subscription updated to ${planId} (${interval}).`);
      await loadWorkspaceBilling();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Subscription update failed");
    } finally {
      setBusyPlan(null);
    }
  };

  const handleRecover = async (action: RecoveryAction) => {
    if (!token) return;
    setRecovering(true);
    setError(null);
    setMessage(null);
    try {
      const res = await fetch("/api/v1/billing/recover", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          action,
          payment_method_last4: action === "update_payment_method" ? "8888" : undefined,
        }),
      });
      if (!res.ok) {
        throw new Error("Payment recovery failed");
      }
      setMessage("Billing status resolved and subscription restored.");
      await loadWorkspaceBilling();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Payment recovery failed");
    } finally {
      setRecovering(false);
    }
  };

  return (
    <div
      data-testid="billing-panel"
      style={{ display: "flex", flexDirection: "column", gap: "24px" }}
    >
      {error && (
        <div
          role="alert"
          data-testid="billing-error-banner"
          style={{
            padding: "12px 16px",
            borderRadius: theme.radii.sm,
            border: "1px solid #fecaca",
            backgroundColor: "#fef2f2",
            color: "#991b1b",
            fontSize: "0.9rem",
          }}
        >
          {error}
        </div>
      )}

      {message && (
        <div
          data-testid="billing-success-banner"
          style={{
            padding: "12px 16px",
            borderRadius: theme.radii.sm,
            border: "1px solid #bbf7d0",
            backgroundColor: "#f0fdf4",
            color: "#166534",
            fontSize: "0.9rem",
          }}
        >
          {message}
        </div>
      )}

      {subscription &&
        (subscription.status === "past_due" ||
          subscription.active_notifications.length > 0) && (
          <div
            data-testid="billing-payment-alert"
            style={{
              padding: "16px",
              borderRadius: theme.radii.sm,
              border: "1px solid #fca5a5",
              backgroundColor: "#fef2f2",
              display: "flex",
              flexDirection: "column",
              gap: "12px",
            }}
          >
            <strong style={{ color: "#991b1b" }}>
              {subscription.active_notifications[0]?.title ?? "Payment failed — action required"}
            </strong>
            <p style={{ margin: 0, color: "#7f1d1d", fontSize: "0.9rem" }}>
              {subscription.active_notifications[0]?.message ??
                "Your latest payment failed. Choose a recovery option below."}
            </p>
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <button
                type="button"
                data-testid="billing-recover-retry"
                disabled={recovering}
                onClick={() => void handleRecover("retry_payment")}
                style={{
                  padding: "8px 14px",
                  borderRadius: theme.radii.sm,
                  border: "none",
                  backgroundColor: theme.colors.primary,
                  color: "#ffffff",
                  cursor: "pointer",
                  fontWeight: 600,
                }}
              >
                Retry Payment
              </button>
              <button
                type="button"
                data-testid="billing-recover-update-card"
                disabled={recovering}
                onClick={() => void handleRecover("update_payment_method")}
                style={{
                  padding: "8px 14px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surface,
                  color: theme.colors.primary,
                  cursor: "pointer",
                  fontWeight: 600,
                }}
              >
                Update Payment Method
              </button>
              <button
                type="button"
                data-testid="billing-recover-downgrade"
                disabled={recovering}
                onClick={() => void handleRecover("downgrade_to_free")}
                style={{
                  padding: "8px 14px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${theme.colors.border}`,
                  backgroundColor: theme.colors.surface,
                  color: theme.colors.textMuted,
                  cursor: "pointer",
                }}
              >
                Downgrade to Free
              </button>
            </div>
          </div>
        )}

      {subscription ? (
        <div
          data-testid="billing-subscription-summary"
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
            gap: "12px",
            padding: "16px",
            borderRadius: theme.radii.sm,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.surfaceMuted,
          }}
        >
          <div>
            <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>Current Plan</div>
            <strong data-testid="billing-current-plan" style={{ fontSize: "1.1rem" }}>
              {subscription.plan_name} ({subscription.billing_interval})
            </strong>
          </div>
          <div>
            <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>Status</div>
            <strong data-testid="billing-current-status" style={{ fontSize: "1.1rem" }}>
              {subscription.status}
            </strong>
          </div>
          <div>
            <div style={{ fontSize: "0.75rem", color: theme.colors.textMuted }}>AI Credits</div>
            <strong data-testid="billing-credits-remaining" style={{ fontSize: "1.1rem" }}>
              {subscription.credits_remaining} / {subscription.monthly_credit_limit} remaining
            </strong>
          </div>
        </div>
      ) : (
        <div
          data-testid="billing-auth-notice"
          style={{
            padding: "12px 16px",
            borderRadius: theme.radii.sm,
            border: `1px solid ${theme.colors.border}`,
            backgroundColor: theme.colors.surfaceMuted,
            color: theme.colors.textMuted,
            fontSize: "0.9rem",
          }}
        >
          {loading
            ? "Loading workspace billing..."
            : "Sign in to view your active subscription, usage, and invoices."}
        </div>
      )}

      <section>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            marginBottom: "12px",
          }}
        >
          <h2 style={{ margin: 0, fontSize: "1.15rem", color: theme.colors.primary }}>
            Subscription Plans
          </h2>
          <div style={{ display: "flex", gap: "8px" }}>
            <button
              type="button"
              data-testid="billing-interval-monthly"
              onClick={() => setBillingInterval("monthly")}
              style={{
                padding: "6px 12px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor:
                  interval === "monthly" ? theme.colors.primary : theme.colors.surface,
                color: interval === "monthly" ? "#ffffff" : theme.colors.primary,
                cursor: "pointer",
                fontSize: "0.85rem",
                fontWeight: 600,
              }}
            >
              Monthly
            </button>
            <button
              type="button"
              data-testid="billing-interval-annual"
              onClick={() => setBillingInterval("annual")}
              style={{
                padding: "6px 12px",
                borderRadius: theme.radii.sm,
                border: `1px solid ${theme.colors.border}`,
                backgroundColor:
                  interval === "annual" ? theme.colors.primary : theme.colors.surface,
                color: interval === "annual" ? "#ffffff" : theme.colors.primary,
                cursor: "pointer",
                fontSize: "0.85rem",
                fontWeight: 600,
              }}
            >
              Annual
            </button>
          </div>
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
            gap: "12px",
          }}
        >
          {plans.map((plan) => {
            const priceCents =
              interval === "annual" ? plan.annual_price_cents : plan.monthly_price_cents;
            const isCurrent =
              subscription?.plan_id === plan.id &&
              subscription?.billing_interval === interval &&
              subscription?.status === "active";
            return (
              <div
                key={plan.id}
                data-testid={`billing-plan-card-${plan.id}`}
                style={{
                  padding: "16px",
                  borderRadius: theme.radii.sm,
                  border: `1px solid ${isCurrent ? theme.colors.accent : theme.colors.border}`,
                  backgroundColor: theme.colors.surface,
                  display: "flex",
                  flexDirection: "column",
                  gap: "10px",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <strong style={{ fontSize: "1rem" }}>{plan.name}</strong>
                  <span style={{ fontWeight: 700, color: theme.colors.primary }}>
                    {formatCents(priceCents)}/{interval === "annual" ? "yr" : "mo"}
                  </span>
                </div>
                <p style={{ margin: 0, fontSize: "0.85rem", color: theme.colors.textMuted }}>
                  {plan.description}
                </p>
                <div style={{ fontSize: "0.8rem", color: theme.colors.primary }}>
                  {plan.monthly_credit_limit.toLocaleString()} AI credits / month
                </div>
                <button
                  type="button"
                  data-testid={`billing-select-plan-${plan.id}`}
                  disabled={busyPlan === plan.id || isCurrent}
                  onClick={() => void handleSelectPlan(plan.id)}
                  style={{
                    marginTop: "auto",
                    padding: "8px 12px",
                    borderRadius: theme.radii.sm,
                    border: "none",
                    backgroundColor: isCurrent ? theme.colors.surfaceMuted : theme.colors.primary,
                    color: isCurrent ? theme.colors.textMuted : "#ffffff",
                    cursor: isCurrent ? "default" : "pointer",
                    fontWeight: 600,
                    fontSize: "0.85rem",
                  }}
                >
                  {isCurrent
                    ? "Current Plan"
                    : busyPlan === plan.id
                      ? "Updating..."
                      : `Choose ${plan.name}`}
                </button>
              </div>
            );
          })}
        </div>
      </section>

      {usage && (
        <section data-testid="billing-usage-section">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              marginBottom: "8px",
            }}
          >
            <h2 style={{ margin: 0, fontSize: "1.15rem", color: theme.colors.primary }}>
              AI Credit Usage & Estimated Costs
            </h2>
            <span style={{ fontSize: "0.9rem", color: theme.colors.textMuted }}>
              Total Estimated Cost: ${usage.total_estimated_cost_usd.toFixed(4)}
            </span>
          </div>
          {usage.records.length === 0 ? (
            <p style={{ margin: 0, fontSize: "0.9rem", color: theme.colors.textMuted }}>
              No paid AI operations recorded yet in this billing period.
            </p>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
                <thead>
                  <tr style={{ borderBottom: `1px solid ${theme.colors.border}`, textAlign: "left" }}>
                    <th style={{ padding: "8px 4px" }}>Operation</th>
                    <th style={{ padding: "8px 4px" }}>Model</th>
                    <th style={{ padding: "8px 4px" }}>Credits</th>
                    <th style={{ padding: "8px 4px" }}>Est. Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {usage.records.map((rec) => (
                    <tr
                      key={rec.id}
                      style={{ borderBottom: `1px solid ${theme.colors.border}` }}
                    >
                      <td style={{ padding: "8px 4px" }}>{rec.operation_type}</td>
                      <td style={{ padding: "8px 4px" }}>{rec.model_name ?? "default"}</td>
                      <td style={{ padding: "8px 4px" }}>{rec.credits_charged}</td>
                      <td style={{ padding: "8px 4px" }}>
                        ${rec.estimated_cost_usd.toFixed(6)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {subscription && (
        <section data-testid="billing-invoices-section">
          <h2 style={{ margin: "0 0 8px 0", fontSize: "1.15rem", color: theme.colors.primary }}>
            Invoices
          </h2>
          {invoices.length === 0 ? (
            <p style={{ margin: 0, fontSize: "0.9rem", color: theme.colors.textMuted }}>
              No invoices issued yet.
            </p>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
                <thead>
                  <tr style={{ borderBottom: `1px solid ${theme.colors.border}`, textAlign: "left" }}>
                    <th style={{ padding: "8px 4px" }}>Invoice #</th>
                    <th style={{ padding: "8px 4px" }}>Plan</th>
                    <th style={{ padding: "8px 4px" }}>Amount</th>
                    <th style={{ padding: "8px 4px" }}>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {invoices.map((inv) => (
                    <tr
                      key={inv.id}
                      style={{ borderBottom: `1px solid ${theme.colors.border}` }}
                    >
                      <td style={{ padding: "8px 4px" }}>{inv.invoice_number}</td>
                      <td style={{ padding: "8px 4px" }}>
                        {inv.plan_id} ({inv.billing_interval})
                      </td>
                      <td style={{ padding: "8px 4px" }}>{formatCents(inv.amount_cents)}</td>
                      <td style={{ padding: "8px 4px" }}>{inv.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}

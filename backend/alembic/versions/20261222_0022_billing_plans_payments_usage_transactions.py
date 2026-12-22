"""billing plans, payments, and usage_transactions tables

Revision ID: 0022_billing_plans_payments_tx
Revises: 0021_content_scenes_approval
Create Date: 2026-12-22 14:25:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0022_billing_plans_payments_tx"
down_revision: str | Sequence[str] | None = "0021_content_scenes_approval"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create billing_plans, billing_payments, and billing_usage_transactions tables."""
    op.create_table(
        "billing_plans",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("monthly_price_cents", sa.Integer(), nullable=False),
        sa.Column("annual_price_cents", sa.Integer(), nullable=False),
        sa.Column("monthly_credit_limit", sa.Integer(), nullable=False),
        sa.Column("max_members", sa.Integer(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_billing_plans")),
    )

    op.create_table(
        "billing_payments",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("subscription_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("invoice_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="stripe"),
        sa.Column("provider_payment_id", sa.String(length=128), nullable=True),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="usd"),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("payment_method_last4", sa.String(length=4), nullable=True),
        sa.Column("failure_reason", sa.String(length=255), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_billing_payments_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["billing_subscriptions.id"],
            name=op.f("fk_billing_payments_subscription_id_billing_subscriptions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["billing_invoices.id"],
            name=op.f("fk_billing_payments_invoice_id_billing_invoices"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_billing_payments")),
    )
    op.create_index(
        op.f("ix_billing_payments_workspace_id"),
        "billing_payments",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_billing_payments_subscription_id"),
        "billing_payments",
        ["subscription_id"],
        unique=False,
    )

    op.create_table(
        "billing_usage_transactions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("subscription_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("usage_record_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("transaction_type", sa.String(length=32), nullable=False),
        sa.Column("operation_type", sa.String(length=64), nullable=False),
        sa.Column("credits_delta", sa.Integer(), nullable=False),
        sa.Column("balance_after", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_billing_usage_transactions_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["billing_subscriptions.id"],
            name=op.f("fk_billing_usage_transactions_subscription_id_billing_subscriptions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["usage_record_id"],
            ["billing_usage_records.id"],
            name=op.f("fk_billing_usage_transactions_usage_record_id_billing_usage_records"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_billing_usage_transactions_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_billing_usage_transactions")),
    )
    op.create_index(
        op.f("ix_billing_usage_transactions_workspace_id"),
        "billing_usage_transactions",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_billing_usage_transactions_subscription_id"),
        "billing_usage_transactions",
        ["subscription_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_billing_usage_transactions_operation_type"),
        "billing_usage_transactions",
        ["operation_type"],
        unique=False,
    )

    now = datetime.now(UTC)
    plans_table = sa.table(
        "billing_plans",
        sa.column("id", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("monthly_price_cents", sa.Integer),
        sa.column("annual_price_cents", sa.Integer),
        sa.column("monthly_credit_limit", sa.Integer),
        sa.column("max_members", sa.Integer),
        sa.column("features", sa.JSON),
        sa.column("is_active", sa.Boolean),
        sa.column("sort_order", sa.Integer),
    )
    op.bulk_insert(
        plans_table,
        [
            {
                "id": "free",
                "created_at": now,
                "updated_at": now,
                "name": "Free",
                "description": "Get started with core discovery and script workflows.",
                "monthly_price_cents": 0,
                "annual_price_cents": 0,
                "monthly_credit_limit": 100,
                "max_members": 2,
                "features": ["discovery_basic", "scripts_basic", "data_export"],
                "is_active": True,
                "sort_order": 0,
            },
            {
                "id": "creator",
                "created_at": now,
                "updated_at": now,
                "name": "Creator",
                "description": "Solo creators producing regular short-form video content.",
                "monthly_price_cents": 2900,
                "annual_price_cents": 29000,
                "monthly_credit_limit": 1000,
                "max_members": 5,
                "features": ["discovery_basic", "scripts_basic", "data_export", "video_studio"],
                "is_active": True,
                "sort_order": 1,
            },
            {
                "id": "pro",
                "created_at": now,
                "updated_at": now,
                "name": "Pro",
                "description": "Growing teams with advanced analytics and collaboration.",
                "monthly_price_cents": 7900,
                "annual_price_cents": 79000,
                "monthly_credit_limit": 5000,
                "max_members": 15,
                "features": [
                    "discovery_basic",
                    "scripts_basic",
                    "data_export",
                    "video_studio",
                    "team_collaboration",
                    "analytics_advanced",
                ],
                "is_active": True,
                "sort_order": 2,
            },
            {
                "id": "agency",
                "created_at": now,
                "updated_at": now,
                "name": "Agency",
                "description": "High-volume agencies with API access and SSO.",
                "monthly_price_cents": 19900,
                "annual_price_cents": 199000,
                "monthly_credit_limit": 25000,
                "max_members": 100,
                "features": [
                    "discovery_basic",
                    "scripts_basic",
                    "data_export",
                    "video_studio",
                    "team_collaboration",
                    "analytics_advanced",
                    "api_access",
                    "sso",
                ],
                "is_active": True,
                "sort_order": 3,
            },
        ],
    )


def downgrade() -> None:
    """Drop billing_usage_transactions, billing_payments, and billing_plans tables."""
    op.drop_index(
        op.f("ix_billing_usage_transactions_operation_type"),
        table_name="billing_usage_transactions",
    )
    op.drop_index(
        op.f("ix_billing_usage_transactions_subscription_id"),
        table_name="billing_usage_transactions",
    )
    op.drop_index(
        op.f("ix_billing_usage_transactions_workspace_id"),
        table_name="billing_usage_transactions",
    )
    op.drop_table("billing_usage_transactions")
    op.drop_index(op.f("ix_billing_payments_subscription_id"), table_name="billing_payments")
    op.drop_index(op.f("ix_billing_payments_workspace_id"), table_name="billing_payments")
    op.drop_table("billing_payments")
    op.drop_table("billing_plans")

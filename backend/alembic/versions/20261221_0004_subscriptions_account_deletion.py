"""subscriptions and account deletion

Revision ID: 0004_subscriptions_deletion
Revises: 0003_accounts_workspaces
Create Date: 2026-12-21 15:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004_subscriptions_deletion"
down_revision: str | Sequence[str] | None = "0003_accounts_workspaces"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add workspace subscription plan, status, and updated_at columns."""
    op.add_column(
        "workspaces",
        sa.Column(
            "subscription_plan",
            sa.String(length=32),
            nullable=False,
            server_default="free",
        ),
    )
    op.add_column(
        "workspaces",
        sa.Column(
            "subscription_status",
            sa.String(length=32),
            nullable=False,
            server_default="active",
        ),
    )
    op.add_column(
        "workspaces",
        sa.Column("subscription_updated_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Drop workspace subscription columns."""
    op.drop_column("workspaces", "subscription_updated_at")
    op.drop_column("workspaces", "subscription_status")
    op.drop_column("workspaces", "subscription_plan")

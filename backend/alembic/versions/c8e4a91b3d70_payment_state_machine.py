"""Alembic revision: payment state machine statuses + transaction_reference."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c8e4a91b3d70"
down_revision: Union[str, None] = "b3f1c07d2a45"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_OLD_STATUSES = (
    "initiated",
    "pending_review",
    "confirmed",
    "rejected",
    "failed",
    "cancelled",
)
_NEW_STATUSES = (
    "pending",
    "processing",
    "verified",
    "provisioning",
    "completed",
    "rejected",
    "failed",
    "provisioning_failed",
)


def upgrade() -> None:
    # 1. Widen the check so we can rewrite rows, then narrow again.
    with op.batch_alter_table("payments") as batch:
        batch.drop_constraint("ck_payments_status", type_="check")
        batch.add_column(
            sa.Column("transaction_reference", sa.String(length=255), nullable=True)
        )
        batch.add_column(
            sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True)
        )

    op.execute(
        """
        UPDATE payments
        SET transaction_reference = COALESCE(
            paystack_reference,
            manual_reference,
            'legacy-' || CAST(id AS TEXT)
        )
        WHERE transaction_reference IS NULL
        """
    )
    op.execute(
        """
        UPDATE payments SET status = CASE status
            WHEN 'initiated' THEN 'pending'
            WHEN 'pending_review' THEN 'pending'
            WHEN 'confirmed' THEN 'verified'
            WHEN 'cancelled' THEN 'failed'
            ELSE status
        END
        """
    )
    op.execute(
        """
        UPDATE payments
        SET status_changed_at = COALESCE(confirmed_at, updated_at, created_at)
        WHERE status_changed_at IS NULL
        """
    )

    with op.batch_alter_table("payments") as batch:
        batch.alter_column(
            "transaction_reference",
            existing_type=sa.String(length=255),
            nullable=False,
        )
        batch.create_unique_constraint(
            "uq_payments_transaction_reference", ["transaction_reference"]
        )
        batch.create_index(
            "ix_payments_transaction_reference", ["transaction_reference"], unique=False
        )
        batch.create_check_constraint(
            "ck_payments_status",
            "status IN ("
            + ", ".join(f"'{s}'" for s in _NEW_STATUSES)
            + ")",
        )


def downgrade() -> None:
    with op.batch_alter_table("payments") as batch:
        batch.drop_constraint("ck_payments_status", type_="check")

    op.execute(
        """
        UPDATE payments SET status = CASE status
            WHEN 'pending' THEN 'pending_review'
            WHEN 'processing' THEN 'initiated'
            WHEN 'verified' THEN 'confirmed'
            WHEN 'provisioning' THEN 'confirmed'
            WHEN 'completed' THEN 'confirmed'
            WHEN 'provisioning_failed' THEN 'confirmed'
            ELSE status
        END
        """
    )

    with op.batch_alter_table("payments") as batch:
        batch.drop_index("ix_payments_transaction_reference")
        batch.drop_constraint("uq_payments_transaction_reference", type_="unique")
        batch.drop_column("status_changed_at")
        batch.drop_column("transaction_reference")
        batch.create_check_constraint(
            "ck_payments_status",
            "status IN ("
            + ", ".join(f"'{s}'" for s in _OLD_STATUSES)
            + ")",
        )

"""v1_5 auth sessions and password reset tokens

Revision ID: b3f1c07d2a45
Revises: 7a2ab4aff0a5
Create Date: 2026-08-11

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b3f1c07d2a45"
down_revision: Union[str, Sequence[str], None] = "7a2ab4aff0a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("actor_type", sa.String(length=20), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "actor_type IN ('customer', 'admin')",
            name="ck_auth_sessions_actor_type",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("jti", name="uq_auth_sessions_jti"),
    )
    op.create_index(
        "ix_auth_sessions_actor", "auth_sessions", ["actor_type", "actor_id"]
    )

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_password_reset_tokens_hash"),
    )
    op.create_index(
        "ix_password_reset_tokens_expires", "password_reset_tokens", ["expires_at"]
    )
    op.create_index(
        op.f("ix_password_reset_tokens_customer_id"),
        "password_reset_tokens",
        ["customer_id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_password_reset_tokens_customer_id"), table_name="password_reset_tokens"
    )
    op.drop_index(
        "ix_password_reset_tokens_expires", table_name="password_reset_tokens"
    )
    op.drop_table("password_reset_tokens")
    op.drop_index("ix_auth_sessions_actor", table_name="auth_sessions")
    op.drop_table("auth_sessions")

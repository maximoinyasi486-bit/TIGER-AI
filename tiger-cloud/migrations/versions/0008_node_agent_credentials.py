"""Add per-node hashed agent credentials.

Revision ID: 0008_node_agent_credentials
Revises: 0007_audit_hash_chain
"""
from alembic import op
import sqlalchemy as sa

revision = "0008_node_agent_credentials"
down_revision = "0007_audit_hash_chain"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cloud_nodes", sa.Column("agent_token_hash", sa.String(64), nullable=True))


def downgrade():
    op.drop_column("cloud_nodes", "agent_token_hash")

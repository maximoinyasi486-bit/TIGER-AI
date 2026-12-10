"""Add service heartbeat timestamps.

Revision ID: 0002_service_heartbeat
Revises: 0001_control_plane_registry
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_service_heartbeat"
down_revision = "0001_control_plane_registry"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "cloud_services",
        sa.Column("last_heartbeat", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_column("cloud_services", "last_heartbeat")

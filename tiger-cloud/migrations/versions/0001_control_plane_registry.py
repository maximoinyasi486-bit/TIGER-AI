"""Create durable control-plane service and deployment registry."""
from alembic import op
import sqlalchemy as sa

revision = "0001_control_plane_registry"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cloud_services",
        sa.Column("service_id", sa.String(128), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("endpoint", sa.String(2048)),
        sa.Column("status", sa.String(64), nullable=False, server_default="unknown"),
        sa.Column("labels", sa.JSON(), nullable=False),
    )
    op.create_table(
        "cloud_deployments",
        sa.Column("deployment_id", sa.String(128), primary_key=True),
        sa.Column("service_id", sa.String(128), sa.ForeignKey("cloud_services.service_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("revision", sa.String(128)),
        sa.Column("message", sa.String(2048)),
    )
    op.create_index("ix_cloud_deployments_service_id", "cloud_deployments", ["service_id"])\n    op.create_table(\n        "cloud_audit_events",\n        sa.Column("event_id", sa.String(64), primary_key=True),\n        sa.Column("event_type", sa.String(128), nullable=False),\n        sa.Column("aggregate_type", sa.String(64), nullable=False),\n        sa.Column("aggregate_id", sa.String(128), nullable=False),\n        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),\n        sa.Column("details", sa.JSON(), nullable=False),\n    )\n    op.create_index("ix_cloud_audit_events_aggregate_id", "cloud_audit_events", ["aggregate_id"])


def downgrade():
    op.drop_index("ix_cloud_audit_events_aggregate_id", table_name="cloud_audit_events")\n    op.drop_table("cloud_audit_events")\n    op.drop_index("ix_cloud_deployments_service_id", table_name="cloud_deployments")
    op.drop_table("cloud_deployments")
    op.drop_table("cloud_services")

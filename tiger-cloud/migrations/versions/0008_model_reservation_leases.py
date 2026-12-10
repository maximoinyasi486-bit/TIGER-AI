"""Add expiring leases to model capacity reservations."""
from alembic import op
import sqlalchemy as sa

revision = "0008_model_reservation_leases"
down_revision = "0007_model_capacity_reservations"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "cloud_model_reservations",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_cloud_model_reservations_expires_at",
        "cloud_model_reservations", ["expires_at"],
    )


def downgrade():
    op.drop_index(
        "ix_cloud_model_reservations_expires_at",
        table_name="cloud_model_reservations",
    )
    op.drop_column("cloud_model_reservations", "expires_at")

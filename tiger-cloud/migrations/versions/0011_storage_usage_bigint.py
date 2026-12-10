"""Widen tenant storage usage counters to 64-bit integers."""
from alembic import op
import sqlalchemy as sa

revision = "0011_storage_usage_bigint"
down_revision = "0010_tenant_storage_usage"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "cloud_storage_usage",
        "used_bytes",
        existing_type=sa.Integer(),
        type_=sa.BigInteger(),
        existing_nullable=False,
    )


def downgrade():
    op.alter_column(
        "cloud_storage_usage",
        "used_bytes",
        existing_type=sa.BigInteger(),
        type_=sa.Integer(),
        existing_nullable=False,
    )

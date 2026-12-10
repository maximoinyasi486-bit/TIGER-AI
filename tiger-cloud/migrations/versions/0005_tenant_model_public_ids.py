"""Add a tenant-unique public model identifier."""
from alembic import op
import sqlalchemy as sa

revision = "0005_tenant_model_public_ids"
down_revision = "0004_tenant_workspaces_tasks_models"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cloud_models", sa.Column("public_model_id", sa.String(128), nullable=True))
    # Existing rows are assigned their former primary key as the public ID.
    op.execute("UPDATE cloud_models SET public_model_id = model_id")
    op.alter_column("cloud_models", "public_model_id", nullable=False)
    op.create_unique_constraint(
        "uq_cloud_models_tenant_public_id", "cloud_models",
        ["tenant_id", "public_model_id"],
    )


def downgrade():
    op.drop_constraint("uq_cloud_models_tenant_public_id", "cloud_models", type_="unique")
    op.drop_column("cloud_models", "public_model_id")

"""Enforce one tenant owner per physical model host node."""
from alembic import op

revision = "0009_global_model_host_node_identity"
down_revision = "0008_model_reservation_leases"
branch_labels = None
depends_on = None


def upgrade():
    # Deliberately fails if historical rows assign one physical node to
    # multiple tenants. Operators must reconcile ownership before upgrade.
    op.drop_constraint(
        "uq_cloud_model_hosts_tenant_node",
        "cloud_model_hosts",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_cloud_model_hosts_node_global",
        "cloud_model_hosts",
        ["node_id"],
    )


def downgrade():
    op.drop_constraint(
        "uq_cloud_model_hosts_node_global",
        "cloud_model_hosts",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_cloud_model_hosts_tenant_node",
        "cloud_model_hosts",
        ["tenant_id", "node_id"],
    )

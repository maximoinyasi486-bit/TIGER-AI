"""Add tamper-evident tenant audit hash chains and append-only trigger.

Revision ID: 0007_audit_hash_chain
Revises: 0006_node_rls
"""
from alembic import op
import hashlib
import json
import sqlalchemy as sa
from datetime import timezone

revision = "0007_audit_hash_chain"
down_revision = "0006_node_rls"
branch_labels = None
depends_on = None


def _digest(row, previous_hash):
    payload = {
        "tenant_id": row["tenant_id"],
        "event_id": row["event_id"],
        "event_type": row["event_type"],
        "aggregate_type": row["aggregate_type"],
        "aggregate_id": row["aggregate_id"],
        "occurred_at": (row["occurred_at"].replace(tzinfo=timezone.utc) if row["occurred_at"].tzinfo is None else row["occurred_at"].astimezone(timezone.utc)).isoformat(),
        "details": row["details"] or {},
        "previous_hash": previous_hash,
        "event_sequence": row["event_sequence"],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def upgrade():
    op.add_column("cloud_audit_events", sa.Column("previous_hash", sa.String(64), nullable=True))
    op.add_column("cloud_audit_events", sa.Column("event_hash", sa.String(64), nullable=True))
    op.add_column("cloud_audit_events", sa.Column("event_sequence", sa.Integer(), nullable=True))
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT tenant_id, event_id, event_type, aggregate_type, aggregate_id, occurred_at, details "
        "FROM cloud_audit_events ORDER BY tenant_id, occurred_at, event_id"
    )).mappings().all()
    previous_by_tenant = {}
    sequence_by_tenant = {}
    for row in rows:
        tenant_id = row["tenant_id"]
        previous = previous_by_tenant.get(tenant_id)
        sequence = sequence_by_tenant.get(tenant_id, 0) + 1
        row_with_sequence = dict(row)
        row_with_sequence["event_sequence"] = sequence
        digest = _digest(row_with_sequence, previous)
        bind.execute(sa.text(
            "UPDATE cloud_audit_events SET previous_hash = :previous, event_hash = :digest, event_sequence = :sequence "
            "WHERE event_id = :event_id"
        ), {"previous": previous, "digest": digest, "sequence": sequence, "event_id": row["event_id"]})
        previous_by_tenant[tenant_id] = digest
        sequence_by_tenant[tenant_id] = sequence
    op.alter_column("cloud_audit_events", "event_hash", existing_type=sa.String(64), nullable=False)
    op.alter_column("cloud_audit_events", "event_sequence", existing_type=sa.Integer(), nullable=False)
    op.create_index("ix_cloud_audit_events_event_hash", "cloud_audit_events", ["event_hash"])
    op.create_unique_constraint("uq_cloud_audit_tenant_sequence", "cloud_audit_events", ["tenant_id", "event_sequence"])
    op.execute("""
        CREATE OR REPLACE FUNCTION tiger_reject_audit_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'TIGER CLOUD audit events are append-only';
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER tiger_audit_append_only
        BEFORE UPDATE OR DELETE ON cloud_audit_events
        FOR EACH ROW EXECUTE FUNCTION tiger_reject_audit_mutation()
    """)


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS tiger_audit_append_only ON cloud_audit_events")
    op.execute("DROP FUNCTION IF EXISTS tiger_reject_audit_mutation()")
    op.drop_constraint("uq_cloud_audit_tenant_sequence", "cloud_audit_events", type_="unique")
    op.drop_index("ix_cloud_audit_events_event_hash", table_name="cloud_audit_events")
    op.drop_column("cloud_audit_events", "event_sequence")
    op.drop_column("cloud_audit_events", "event_hash")
    op.drop_column("cloud_audit_events", "previous_hash")

from pathlib import Path

p = Path("backend/app/cloud.py")
tp = Path("backend/tests/test_cloud_control_plane.py")
s = p.read_text()
t = tp.read_text()

helper_start = "def _record_cloud_notification("
assert s.count(helper_start) == 1, "Notification helper missing or duplicated"

old = '''        (
            str(uuid4()), workspace_id, alert_id, event_type,
            severity, code, message, _now(),
        ),
    )


class WorkerCreate(BaseModel):'''

new = '''        (
            str(uuid4()), workspace_id, alert_id, event_type,
            severity, code, message, _now(),
        ),
    )

    # Keep notification storage bounded per workspace.
    cutoff = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
    db.execute(
        """DELETE FROM cloud_alert_notifications
           WHERE workspace_id=? AND created_at<?""",
        (workspace_id, cutoff),
    )
    db.execute(
        """DELETE FROM cloud_alert_notifications
           WHERE workspace_id=? AND notification_id NOT IN (
               SELECT notification_id FROM cloud_alert_notifications
               WHERE workspace_id=?
               ORDER BY created_at DESC LIMIT 1000
           )""",
        (workspace_id, workspace_id),
    )


class WorkerCreate(BaseModel):'''

assert s.count(old) == 1, "Notification helper ending anchor mismatch"
s = s.replace(old, new, 1)

test_name = "test_cloud_notification_retention_removes_expired_records"
assert test_name not in t, "Retention test already exists"

t += '''

def test_cloud_notification_retention_removes_expired_records(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from backend.app import cloud

    make_client(tmp_path, monkeypatch)
    cloud._init()

    workspace_id = "notification-retention-workspace"
    expired_at = (
        datetime.now(timezone.utc) - timedelta(days=91)
    ).isoformat()

    with cloud._connect() as db:
        db.execute(
            """INSERT INTO cloud_alert_notifications(
                notification_id,workspace_id,alert_id,event_type,severity,
                code,message,created_at,read_at
            ) VALUES(?,?,?,?,?,?,?,?,NULL)""",
            (
                "expired-notification", workspace_id, "old-alert",
                "opened", "warning", "old_code", "Old notification",
                expired_at,
            ),
        )

        cloud._record_cloud_notification(
            db, workspace_id, "new-alert", "opened",
            "warning", "new_code", "New notification",
        )

        rows = db.execute(
            """SELECT notification_id FROM cloud_alert_notifications
               WHERE workspace_id=? ORDER BY created_at""",
            (workspace_id,),
        ).fetchall()

    ids = {row["notification_id"] for row in rows}
    assert "expired-notification" not in ids
    assert len(ids) == 1
    assert next(iter(ids)) != "expired-notification"
'''

compile(s, str(p), "exec")
compile(t, str(tp), "exec")
p.write_text(s)
tp.write_text(t)
print("Notification retention and bounded storage added.")

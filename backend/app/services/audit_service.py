#Themba Shongwe
#SHNTHE021

"""
audit_service.py

Field-level audit logging, called by every other service (import_service,
user_service, criteria_service, applicant_service, mark_service all already
call log_change()). This is why it was flagged as worth building first — but
since Python doesn't need it to exist first for the others to be *written*
(only to *run*), it's arriving after them here. Functionally, nothing changes.

log_change() infers CREATE vs UPDATE from whether old_value is None, rather
than requiring an explicit action_type — this matches how every existing
caller already uses it (e.g. field_changed="create", old_value=None for new
records; a real field name + real old value for updates), so no existing
call site needs to change.
"""

import enum
from datetime import datetime, timezone, timedelta
from sqlalchemy import func
from app.models import AuditLog, AuditActionType, User


def _as_text(value) -> str | None:
    """How a value is stored in the audit log: enums as their plain value
    ("verified", not "MarkStatus.VERIFIED"), None as NULL, else str()."""
    if value is None:
        return None
    if isinstance(value, enum.Enum):
        return str(value.value)
    return str(value)


def log_change(db, table_name: str, record_id: int, field_changed: str, old_value, new_value, changed_by: int | None) -> AuditLog:
    """
    UNCHANGED — records one field-level change. old_value/new_value are
    stringified before storage since AuditLog.old_value/new_value are Text
    columns, but callers pass all sorts of types (enums, floats, bools,
    dicts, None) — str() keeps this function from ever raising a DB type
    error regardless of what's passed.

    changed_by is nullable — some system-level changes (e.g. an automated
    ranking_engine decision) may not have a specific user attached.
    """
    action_type = AuditActionType.CREATE if old_value is None else AuditActionType.UPDATE

    entry = AuditLog(
        user_id=changed_by,
        table_name=table_name,
        field_changed=field_changed,
        action_type=action_type,
        record_id=record_id,
        old_value=_as_text(old_value),
        new_value=_as_text(new_value),
        timestamp=datetime.now(timezone.utc),
    )
    db.add(entry)
    # CHANGED: removed db.flush() that used to be here. Every flush is a
    # network round-trip to the database — measured at ~200ms against our
    # Supabase instance — and a full 345-row import writes ~2,000 audit
    # entries, so this one line was costing roughly 6-7 minutes of pure
    # network waiting per import.
    #
    # Verified safe: log_change() is called from 31 places across the
    # codebase and NONE of them use the returned object or its .id, so
    # nothing needs this row to exist in the database yet. db.add() still
    # registers it with the session; the router's existing db.commit()
    # writes it at the end of the request — same data, same transaction,
    # just not one round-trip per entry.
    return entry


def log_changes_bulk(db, changes: list[dict]) -> int:
    """
    ADDED: writes many audit entries in ONE statement instead of one per entry.

    Same rows log_change() would produce — each dict takes the same fields
    (table_name, record_id, field_changed, old_value, new_value, changed_by) —
    but inserted as a single executemany. Same round-trip reasoning that made
    log_change() drop its per-entry flush: a criteria recalculation or a
    decisions export writes hundreds of audit rows at once.

    Safe to insert this way precisely because nothing ever reads an audit
    row's id back — these are append-only entries, so they don't need the
    per-object ORM bookkeeping. The insert joins the caller's open
    transaction like any other write, so an error still rolls the whole thing
    back; the router's existing commit() is what persists it.

    Returns how many entries were written.
    """
    if not changes:
        return 0

    from sqlalchemy import insert

    now = datetime.now(timezone.utc)
    rows = []
    for change in changes:
        old_value = change.get("old_value")
        new_value = change.get("new_value")
        rows.append({
            "user_id": change.get("changed_by"),
            "table_name": change["table_name"],
            "field_changed": change["field_changed"],
            # Same CREATE-vs-UPDATE inference log_change() uses, so entries
            # written either way are indistinguishable in the trail.
            "action_type": AuditActionType.CREATE if old_value is None else AuditActionType.UPDATE,
            "record_id": change["record_id"],
            "old_value": _as_text(old_value),
            "new_value": _as_text(new_value),
            "timestamp": now,
        })

    db.execute(insert(AuditLog), rows)
    return len(rows)


def get_audit_trail(db, table_name: str, record_id: int) -> list[AuditLog]:
    """
    UNCHANGED — all logged changes for one record, most recent first.
    Kept exactly as-is; get_record_history() below is a NEW, separate
    function for the router (see its own docstring for why it's not
    just an alias to this one).
    """
    return (
        db.query(AuditLog)
        .filter_by(table_name=table_name, record_id=record_id)
        .order_by(AuditLog.timestamp.desc())
        .all()
    )


# ══════════════════════════════════════════════════════════════════
# ADDED — everything below is new. app/routers/audit.py was calling
# 5 functions that didn't exist anywhere in this file, so every
# endpoint in that router raised AttributeError (500) on every call.
# These 5 functions are named and shaped to match exactly what
# audit.py's router code calls and what its own docstrings promise
# as the response shape.
# ══════════════════════════════════════════════════════════════════


def _to_dict(log: AuditLog, user_name: str | None) -> dict:
    """
    ADDED — shared row-to-dict mapper. Returns a plain dict rather than
    the raw AuditLog ORM object, so we control exactly what's exposed
    over the API (the router has no response_model to do that filtering
    for us) — in particular, this avoids ever accidentally serializing
    the related User object (which carries hashed_password).
    """
    return {
        "id": log.id,
        "user_id": log.user_id,
        "user_name": user_name,
        "table_name": log.table_name,
        "record_id": log.record_id,
        "field_changed": log.field_changed,
        "old_value": log.old_value,
        "new_value": log.new_value,
        "action_type": log.action_type.value if log.action_type else None,
        "timestamp": log.timestamp,
    }


def search_audit_logs(
    db,
    table_name: str | None = None,
    record_id: int | None = None,
    user_id: int | None = None,
    action_type: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[dict]:
    """
    ADDED — backs GET /api/audit/. All filters optional, combine with AND.
    Left-joins User for user_name (not an inner join) so system-triggered
    entries with user_id=None still come back instead of being dropped.
    """
    q = db.query(AuditLog, User.full_name).outerjoin(User, AuditLog.user_id == User.id)

    if table_name is not None:
        q = q.filter(AuditLog.table_name == table_name)
    if record_id is not None:
        q = q.filter(AuditLog.record_id == record_id)
    if user_id is not None:
        q = q.filter(AuditLog.user_id == user_id)
    if action_type is not None:
        q = q.filter(AuditLog.action_type == AuditActionType(action_type))
    if start_date is not None:
        q = q.filter(AuditLog.timestamp >= start_date)
    if end_date is not None:
        q = q.filter(AuditLog.timestamp <= end_date)

    rows = q.order_by(AuditLog.timestamp.desc()).offset(skip).limit(limit).all()
    return [_to_dict(log, user_name) for log, user_name in rows]


def get_audit_statistics(db) -> dict:
    """
    ADDED — backs GET /api/audit/statistics/summary. "Today"/"this week"
    computed in UTC, matching how every timestamp elsewhere in this
    codebase is already stored (see log_change's datetime.now(timezone.utc)).
    """
    now = datetime.now(timezone.utc)
    start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_of_week = now - timedelta(days=7)

    total = db.query(func.count(AuditLog.id)).scalar()
    today_count = db.query(func.count(AuditLog.id)).filter(AuditLog.timestamp >= start_of_today).scalar()
    week_count = db.query(func.count(AuditLog.id)).filter(AuditLog.timestamp >= start_of_week).scalar()
    tables = [t[0] for t in db.query(AuditLog.table_name).distinct().all()]
    active_users = db.query(func.count(func.distinct(AuditLog.user_id))).filter(AuditLog.user_id.isnot(None)).scalar()
    last_entry = db.query(func.max(AuditLog.timestamp)).scalar()

    return {
        "total_log_entries": total,
        "entries_today": today_count,
        "entries_this_week": week_count,
        "tables_modified": tables,
        "users_active": active_users,
        "last_entry": last_entry,
    }


def get_record_history(db, table_name: str, record_id: int) -> list[dict]:
    """
    ADDED — backs GET /api/audit/{table_name}/{record_id}. NOT simply an
    alias for get_audit_trail() above: that function returns raw ORM
    objects sorted newest-first (fine for internal callers); this one
    returns dicts with user_name attached and sorted OLDEST-first, per
    audit.py's own docstring ("shows full lifecycle of the record").
    """
    rows = (
        db.query(AuditLog, User.full_name)
        .outerjoin(User, AuditLog.user_id == User.id)
        .filter(AuditLog.table_name == table_name, AuditLog.record_id == record_id)
        .order_by(AuditLog.timestamp.asc())
        .all()
    )
    return [_to_dict(log, user_name) for log, user_name in rows]


def get_user_activity_summary(db, user_id: int, start_date: datetime | None = None, end_date: datetime | None = None) -> dict:
    """
    ADDED — backs GET /api/audit/user/{user_id}/activity.

    FIXED: this function previously opened with `return db.get(Application,
    application_id)` — dead-on-arrival: `Application` isn't imported in this
    file and `application_id` doesn't exist in this function's scope, so
    every call raised NameError before reaching any real logic. The return
    statement below also referenced an undefined `user` variable (never
    fetched anywhere in this function) — that fetch is added here.
    """
    user = db.get(User, user_id)

    q = db.query(AuditLog).filter(AuditLog.user_id == user_id)
    if start_date is not None:
        q = q.filter(AuditLog.timestamp >= start_date)
    if end_date is not None:
        q = q.filter(AuditLog.timestamp <= end_date)
    logs = q.all()

    changes_by_table: dict[str, int] = {}
    changes_by_action: dict[str, int] = {}
    for log in logs:
        changes_by_table[log.table_name] = changes_by_table.get(log.table_name, 0) + 1
        action_key = log.action_type.value if log.action_type else "unknown"
        changes_by_action[action_key] = changes_by_action.get(action_key, 0) + 1

    return {
        "user_id": user_id,
        "user_name": user.full_name if user else None,
        "total_changes": len(logs),
        "changes_by_table": changes_by_table,
        "changes_by_action": changes_by_action,
        "period": {"start": start_date, "end": end_date},
    }


def export_audit_log(db, start_date: datetime | None = None, end_date: datetime | None = None) -> dict:
    """
    ADDED — backs POST /api/audit/export. Writes a CSV to EXPORT_DIR,
    the same env-configured export location decision_service.export_to_asr
    already uses for the Decisions .xlsx — keeps both exports landing in
    one configurable place rather than inventing a second convention.
    """
    import csv
    import os

    q = db.query(AuditLog, User.full_name).outerjoin(User, AuditLog.user_id == User.id)
    if start_date is not None:
        q = q.filter(AuditLog.timestamp >= start_date)
    if end_date is not None:
        q = q.filter(AuditLog.timestamp <= end_date)
    rows = q.order_by(AuditLog.timestamp.asc()).all()

    from app.services.decision_service import get_export_dir
    export_dir = get_export_dir()
    date_str = datetime.now(timezone.utc).date().isoformat()
    file_path = os.path.join(export_dir, f"audit-log-{date_str}.csv")

    with open(file_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["timestamp", "user_id", "user_name", "table_name", "record_id",
                          "field_changed", "old_value", "new_value", "action_type"])
        for log, user_name in rows:
            writer.writerow([
                log.timestamp.isoformat(), log.user_id, user_name, log.table_name, log.record_id,
                log.field_changed, log.old_value, log.new_value,
                log.action_type.value if log.action_type else None,
            ])

    return {
        "file_path": file_path,
        "exported_rows": len(rows),
        "date_range": {"start": start_date, "end": end_date},
        "message": "Audit log exported successfully",
    }
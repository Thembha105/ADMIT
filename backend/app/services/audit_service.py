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
 
from datetime import datetime, timezone
from app.models import AuditLog, AuditActionType
 
 
def log_change(db, table_name: str, record_id: int, field_changed: str, old_value, new_value, changed_by: int | None) -> AuditLog:
    """
    Records one field-level change. old_value/new_value are stringified before
    storage since AuditLog.old_value/new_value are Text columns, but callers
    pass all sorts of types (enums, floats, bools, dicts, None) — str() keeps
    this function from ever raising a DB type error regardless of what's passed.
 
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
        old_value=str(old_value) if old_value is not None else None,
        new_value=str(new_value) if new_value is not None else None,
        timestamp=datetime.now(timezone.utc),
    )
    db.add(entry)
    db.flush()  # router commits, same convention as every other service
    return entry
 
 
def get_audit_trail(db, table_name: str, record_id: int) -> list[AuditLog]:
    """
    All logged changes for one record, most recent first. Not currently wired
    to any of the 7 confirmed pages (audit visibility in the UI is still an
    open question — see handoff notes), but this is the read path a future
    "history" tab would use, so it's here even though nothing calls it yet.
    """
    return (
        db.query(AuditLog)
        .filter_by(table_name=table_name, record_id=record_id)
        .order_by(AuditLog.timestamp.desc())
        .all()
    )
 
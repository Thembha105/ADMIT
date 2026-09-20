#Themba Shongwe
#SHNTHE021

import enum
from datetime import datetime, timezone
from sqlalchemy.orm import relationship
from app.database import Base

from sqlalchemy import(
    Column,
    Integer,
    String,
    Float,
    Boolean,
    ForeignKey,
    DateTime,
    Enum,
    JSON,
    Text,
    UniqueConstraint,
    Table,
)


#ENUMS: fixed values which we use consistently

class UserRole(str, enum.Enum):
    ADMIN = "admin"
    CONVENER = "convener"
    COMMITTEE_MEMBER = "committee_member"

class ApplicantPathway(str, enum.Enum):
    CSC05 = "csc05" #internal, UCT students
    CSC06 = "csc06" #external(non-UCT/international) students

class MarkSource(str, enum.Enum):#links with pathway.
    UCT = "uct"  # From UCT/PeopleSoft (batch import)
    EXTERNAL = "external"  # From external institution (manual entry)

class MarkStatus(str, enum.Enum): #Verification state of an imported mark.
    PENDING_VERIFICATION = "pending_verification"  # Just imported, awaiting review
    VERIFIED = "verified"  # Admin/committee confirmed correctness
    REJECTED = "rejected"  # Flagged as erroneous or suspicious

class ApplicationStatus(str, enum.Enum):#for application life cycle
    APPLIED = "applied"
    REVIEWED = "reviewed"
    DECISION_PENDING = "decision_pending"  # no longer set by the system; kept so existing rows stay valid
    READY_TO_REGISTER = "ready_to_register"  # ADDED: the convener has given a Firm Offer


class DecisionStatus:#final admission status
    # CHANGED: no longer an enum. AdmissionDecision.decision_status is free
    # text holding the decision in ASR's own words (e.g. "Conditional Offer:
    # Change application from CSC05 to CSC06"), written by the page where
    # decisions are made. These are only the words the system writes by
    # itself (criteria recalculation, committee vote outcome).
    UNDER_REVIEW = "Under Review"
    CONDITIONALLY_ACCEPTED = "Conditional Offer"
    ACCEPTED = "Firm Offer"
    REJECTED = "Deny: Not competitive"

class AuditActionType(str, enum.Enum):# Type of auditlog action
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"

class CommitteeVoteChoice(str, enum.Enum):
    """
    ADDED: accept/reject only — no abstain, matching the committee's process
    (each member votes accept or reject on a borderline applicant).
    """
    ACCEPT = "accept"
    REJECT = "reject"




#CLASSES: entities represented within the database.


class User(Base):
    """
    Users of the ADMIT system.
    
    Represents admins, conveners, and committee members.
    is_active tracks whether the user is currently part of the admissions process.
    """
    __tablename__ = "users"
 
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, nullable=False, index=True)
    username = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=False)
    full_name = Column(String, nullable=False)
    role = Column(Enum(UserRole), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)  # Is user still part of admissions?
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
 
    # Relationships
    audit_logs = relationship("AuditLog", back_populates="user")
    criteria_set = relationship("Criteria", back_populates="set_by_user")
    programs_convened = relationship("Program", back_populates="convener")  # Programs this user convenes (M:1 from Program)
 
 
class Program(Base):
    """
    Degree programme for admission.
    
    For now, only CS Honours is active. Future programmes can be added without schema changes.
    Each program has exactly one convener (M:1 — a convener can manage multiple programs,
    but a program cannot have more than one convener).
    """
    __tablename__ = "programs"
 
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)  # e.g., "CS Honours"
    code = Column(String, unique=True, nullable=False, index=True)  # e.g., "CSC3003S"
    convener_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # One convener per program
    is_active = Column(Boolean, default=True, nullable=False)  # Is admission currently open?
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
 
    # Relationships
    criteria = relationship("Criteria", back_populates="program")
    applications = relationship("Application", back_populates="program")
    convener = relationship("User", back_populates="programs_convened")
 
 
class Criteria(Base):
    """
    Admission requirements/thresholds for a program.
    
    Single source of truth per program (backlog item 5).
    Conveners set threshold_accept and threshold_reject to automatically rank applicants.
    All changes logged to audit trail.
    """
    __tablename__ = "criteria"
 
    id = Column(Integer, primary_key=True, index=True)
    program_id = Column(Integer, ForeignKey("programs.id"), nullable=False)

    # ADDED: which applicant pathway these thresholds apply to.
    # CSC05 (internal, UCT undergrads) and CSC06 (external/IT applicants)
    # are two routes into the same programme, and the client brief states
    # criteria "vary by applicant institution and programme" — so a single
    # threshold pair per programme could not represent the real rules.
    # Previously there was one Criteria row per programme, which is why
    # Criteria.tsx's two-section CSC05/CSC06 layout had nowhere to save to.
    source = Column(Enum(ApplicantPathway), nullable=False)
 
    # Thresholds for automatic accept/reject
    threshold_accept = Column(Float, nullable=False)  # Min average to accept
    threshold_reject = Column(Float, nullable=False)  # Max average to reject (below = rejected)
 
    # Flexible weighting rules (e.g., "weight recent courses higher")
    weighting_rules = Column(JSON, nullable=True)
 
    # Audit trail: which convener set these?
    set_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
 
    # Relationships
    program = relationship("Program", back_populates="criteria")
    set_by_user = relationship("User", back_populates="criteria_set")
 
    # CHANGED: was UniqueConstraint("program_id") — one criteria row per
    # programme. Now one row per (programme, pathway), so CS Honours can
    # hold separate CSC05 and CSC06 thresholds simultaneously.
    __table_args__ = (
        UniqueConstraint("program_id", "source", name="uq_criteria_per_program_source"),
    )
 
 
class Applicant(Base):
    """
    Prospective student record.
    
    Represents either an internal (CSC05) or external (CSC06) applicant.
    source determines which mark table is used for ranking.
    Motivation text comes from Microsoft Forms submission.
    """
    __tablename__ = "applicants"
 
    id = Column(Integer, primary_key=True, index=True)
    student_number = Column(String, unique=True, nullable=False, index=True)
    first_name = Column(String, nullable=False)
    last_name = Column(String, nullable=False)
    email = Column(String, nullable=True)
 
    # Pathway: are they internal or external?
    source = Column(Enum(ApplicantPathway), nullable=False)
    
    # Institution (for external/CSC06 applicants)
    institution = Column(String, nullable=True)
 
    # External (CSC06) screening fields — populated only when source == CSC06.
    # Mirrors the manual screening committee members currently do by hand
    # (ITApplicationProcessing sheet: HasMinViableMarks, CorrectPrevDegree, DegreeCompleted).
    has_min_viable_marks = Column(Boolean, nullable=True)  # Enough transcript info to assess at all?
    correct_prev_degree = Column(Boolean, nullable=True)  # Is prior qualification an appropriate equivalent?
    degree_completed = Column(Boolean, nullable=True)  # Has the prior qualification already been conferred?
 
    # Motivation (from Microsoft Forms)
    motivation_text = Column(Text, nullable=True)
    motivation_submitted_at = Column(DateTime, nullable=True)
    motivation_included_in_review = Column(Boolean, default=False)
 
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
 
    # Relationships
    applications = relationship("Application", back_populates="applicant")
    marks = relationship("Mark", back_populates="applicant")
    documents = relationship("ApplicantDocument", back_populates="applicant")
 
    __table_args__ = (
        UniqueConstraint("student_number", name="uq_applicant_student_number"),
    )
 
 
 
 
class Mark(Base):
    """
    Single consolidated mark table for both UCT and external sources.
    
    Why consolidated instead of separate tables?
    - Reduces code duplication in criteria engine (single query, not branching logic)
    - Easier reporting (UNION unnecessary, query once)
    - Supports mixed data scenarios (applicant submits both UCT + external credentials)
    - Simpler queries like "get all marks for applicant X"
    
    Field logic:
    - source: "uct" or "external" — which table this originally came from
    - course_id: only populated for UCT (e.g., "CSC2001F")
    - course_name: only populated for external (e.g., "Calculus II")
    - verified/status: verification flags (backlog item 4 — validate records)
    - equivalency_adjustment: only for external marks
    """
    __tablename__ = "marks"
 
    id = Column(Integer, primary_key=True, index=True)
    applicant_id = Column(Integer, ForeignKey("applicants.id"), nullable=False)
 
    # Mark source: UCT (PeopleSoft import) or External (manual entry)
    source = Column(Enum(MarkSource), nullable=False)
 
    # Common fields
    mark = Column(Float, nullable=False)  # The actual grade (0-100)
    verified = Column(Boolean, default=False)  # Has someone confirmed this is correct?
    status = Column(Enum(MarkStatus), nullable=True)  # For UCT: pending, verified, rejected
 
    # UCT-specific (populated only if source == "uct")
    course_id = Column(String, nullable=True)  # e.g., "CSC2001F", "CSC3002S"
 
    # External-specific (populated only if source == "external")
    course_name = Column(String, nullable=True)  # Student's course name from transcript
    prev_institution = Column(String, nullable=True)  # Where they studied
    equivalency_adjustment = Column(Float, default=1.0, nullable=False)  # Adjustment factor
 
    # Audit trail
    entered_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
 
    # Relationships
    applicant = relationship("Applicant", back_populates="marks")
 
    __table_args__ = (
        UniqueConstraint("applicant_id", "course_id", "source", name="uq_mark_per_course_per_source"),
    )
  
 
class Application(Base):
    """
    Links an Applicant to a Program.
    
    Tracks the lifecycle Status (applied -> reviewed -> ready_to_register),
    kept in step automatically by application_service.sync_status(). The
    decision itself (in ASR's words) is in AdmissionDecision, and the
    faculty's own record of the application (from the latest ASR) is in the
    asr_program_* columns.
    """
    __tablename__ = "applications"
 
    id = Column(Integer, primary_key=True, index=True)
    applicant_id = Column(Integer, ForeignKey("applicants.id"), nullable=False)
    program_id = Column(Integer, ForeignKey("programs.id"), nullable=False)
 
    # Application status (not the same as decision_status)
    status = Column(
        Enum(ApplicationStatus),
        default=ApplicationStatus.APPLIED,
        nullable=False
    )
    # ADDED: the faculty's own record of this application, copied from the
    # latest ASR import (Program Action / Program Status columns). Compared
    # against this system's decision to flag inconsistencies — see
    # application_service.asr_mismatch().
    asr_program_action = Column(String, nullable=True)  # e.g. "DDEF", "ADMT", "COND", "DEIN", "DENY", "WADM"
    asr_program_status = Column(String, nullable=True)  # e.g. "APPLICANT", "ADMITTED", "CANCELLED"
    asr_program_reason = Column(String, nullable=True)  # e.g. "HOD", "COMP", "ENRQ", "NDPC"
    asr_updated_at = Column(DateTime, nullable=True)    # when the ASR last changed either field
    is_late = Column(Boolean, default=False, nullable=False)  # Submitted after the deadline. Not a raw ASR field — Extracted's "Late" is computed (Application Date vs. cutoff), so this must be derived by import_service/application_service logic, not copied straight from a column.
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
 
    # Relationships
    applicant = relationship("Applicant", back_populates="applications")
    program = relationship("Program", back_populates="applications")
    decisions = relationship("AdmissionDecision", back_populates="application")
 
 
class AdmissionDecision(Base):
    """
    The admission decision for an application — ONE row per application
    (unique constraint below), updated in place as marks, criteria, votes or
    the convener change it. Every change is audit-logged.

    decision_status holds the decision in ASR's own words ("Firm Offer",
    "Conditional Offer", "Deny: Not competitive", "Under Review", ...).
    decision_type says who made it: "automated" (criteria thresholds),
    "committee_vote" or "convener_decision". exported_at is when it was last
    sent to the faculty in a Decisions export (cleared when it changes).
    """
    __tablename__ = "admission_decisions"
 
    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id"), nullable=False)
 
    # Final decision
    decision_status = Column(Text, nullable=False)  # ASR wording, e.g. "Firm Offer", "Conditional Offer: ..."
    decision_type = Column(String, nullable=True)  # "automated", "manual", "committee_vote"
 
    condition_text = Column(Text, nullable=True)  # e.g., "conditional on final transcript"
 
    # When was it made and exported?
    decision_date = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    exported_at = Column(DateTime, nullable=True)  # When sent to ASR
 
    # Relationships
    application = relationship("Application", back_populates="decisions")

    # CHANGED: an application keeps exactly ONE decision row, updated in
    # place. It used to accumulate a new row per re-evaluation, so a few
    # threshold edits left a single student with a dozen rows. This
    # constraint is the backstop that stops that coming back.
    __table_args__ = (
        UniqueConstraint("application_id", name="uq_decision_per_application"),
    )


class CommitteeVote(Base):
    """
    ADDED: one committee member's vote on one application.

    Exists to resolve a real gap: the frontend always modelled three
    structured per-member votes; the backend only ever stored a free-text
    summary. This table is the votes themselves (the free-text summary
    column, decision_reason, has since been removed).

    Locking rule (per the finalised spec): once a member submits a vote, it
    is PERMANENT — they cannot vote again on this application, and the
    service layer enforces this (see committee_vote_service.cast_vote),
    not just the UI. The unique constraint below still exists, but it
    guards against a genuine double-insert race, not "vote again to
    change your mind" — that path is explicitly rejected.
    """
    __tablename__ = "committee_votes"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id"), nullable=False)
    voter_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    vote = Column(Enum(CommitteeVoteChoice), nullable=False)
    voted_at = Column(DateTime, nullable=False)

    application = relationship("Application")
    voter = relationship("User")

    __table_args__ = (
        UniqueConstraint("application_id", "voter_id", name="uq_vote_per_member_per_application"),
    )

 
 
class AuditLog(Base):
    """
    Field-level audit trail of all system changes.
    
    Every create/update/delete is logged with who did it, what changed, old value, new value.
    Supports full audit trail for backlog item 5 (convener changes) and item 6 (incremental updates).
    """
    __tablename__ = "audit_logs"
 
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # Who made the change?
 
    # What changed?
    table_name = Column(String, nullable=False)  # "Applicant", "Mark", "AdmissionDecision", etc.
    field_changed = Column(String, nullable=False)  # "mark", "status", "threshold_accept", etc.
    action_type = Column(Enum(AuditActionType), nullable=False)  # CREATE, UPDATE, DELETE
 
    # Which record?
    record_id = Column(Integer, nullable=False)  # PK of the changed record
 
    # Before/after
    old_value = Column(Text, nullable=True)  # Previous value
    new_value = Column(Text, nullable=True)  # New value
 
    # When?
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
 
    # Relationships
    user = relationship("User", back_populates="audit_logs")
 
 
class ApplicantDocument(Base):
    """
    Metadata for applicant documents stored in Supabase Storage.
    
    Actual PDFs/files are stored in object storage (not in PostgreSQL).
    This table tracks the metadata and links to the storage location.
    Supports backlog item 2 (upload/view interfaces per role).
    """
    __tablename__ = "applicant_documents"
 
    id = Column(Integer, primary_key=True, index=True)
    applicant_id = Column(Integer, ForeignKey("applicants.id"), nullable=False)
 
    # Document metadata
    document_type = Column(String, nullable=False)  # "transcript", "id_copy", "degree_cert"
    filename = Column(String, nullable=False)  # Original filename
    
    # Path in Supabase Storage bucket
    storage_path = Column(String, nullable=False)  # e.g., "applicants/123/transcript.pdf"
    
    # When was it uploaded?
    uploaded_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
 
    # Relationships
    applicant = relationship("Applicant", back_populates="documents")
 
    __table_args__ = (
        UniqueConstraint("applicant_id", "document_type", name="uq_applicant_doc_type"),
    )


class ImportBatch(Base):
     """
     Record of a single import run (backlog: import history / auditability).
  
     Without this, a completed import only leaves scattered AuditLog rows (one per
     field changed) with no single record of "this import ran, from these files,
     with this outcome." ImportBatch persists the summary import_service.import_snapshot()
     already computes (see ImportResult), so the Import page can show history —
     not just the result of the import that just ran.
     """
     __tablename__ = "import_batches"
  
     id = Column(Integer, primary_key=True, index=True)
     imported_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
     program_id = Column(Integer, ForeignKey("programs.id"), nullable=False)
  
     # What was uploaded
     filenames = Column(JSON, nullable=False)  # e.g. ["ASR_October_2022.xlsx", "UCT_Marks_Dec.xlsx"]
     sheets_detected = Column(JSON, nullable=True)  # e.g. ["ASR_October_2022.xlsx:ASR (asr)", ...]
     unrecognized_sheets = Column(JSON, nullable=True)  # sheets that couldn't be identified — surfaced, not silently dropped
  
     # Outcome summary (mirrors import_service.ImportResult)
     applicants_created = Column(Integer, default=0, nullable=False)
     applicants_updated = Column(Integer, default=0, nullable=False)
     applications_created = Column(Integer, default=0, nullable=False)
     marks_created = Column(Integer, default=0, nullable=False)
     marks_updated = Column(Integer, default=0, nullable=False)
     rows_skipped = Column(Integer, default=0, nullable=False)
     rows_not_cs_honours = Column(Integer, default=0, nullable=False)  # ADDED: ASR rows for other programmes, ignored
     flagged_count = Column(Integer, default=0, nullable=False)  # count of deduplicate() flags raised
  
     imported_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
  
     # Relationships
     imported_by = relationship("User")
     program = relationship("Program")
class InstitutionEquivalency(Base):   
     """
     Lookup table for per-institution mark adjustment (CSC06 only).
     
     Used to normalize marks from different institutions to UCT standards.
     e.g., Institution A marks are typically inflated 5%, so adjustment_factor = 0.95
     """
     __tablename__ = "institution_equivalencies"
  
     id = Column(Integer, primary_key=True, index=True)
     institution_name = Column(String, nullable=False)  # e.g., "University of Ghana"
     adjustment_factor = Column(Float, nullable=False)  # e.g., 0.95 (apply 5% reduction)
  
     __table_args__ = (
         UniqueConstraint("institution_name", name="uq_institution_name"),
     )
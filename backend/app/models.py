import enum
from datetime import datetime, timezone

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
    UniqueConstraint,
)

from sqlalchemy.orm import relationship

from app.database import Base


#ENUMS: fixed values which we use consistently

class UserRole(str, enum.Enum):
    ASMIN = "admin"
    CONVENER = "convener"
    COMMITTEE_MEMBER = "committe"\

class ApplicantPathway(str, enum.Enum):
    CSC05 = "csc05" #internal, UCT students
    CSC06 = "csc06" #external(non-UCT/international) students

class ApplicationStatus(str, enum.Enum):
    APPLIED = "applied"
    REVIEWING = "reviewing"
    CONDITIONALLY_ACCEPTED = "conditionally_accepted"
    ACCEPTED = "accepted"
    REJECTED = "rejected"

#CLASSES: entities represented within the database.

class User(Base): #stores the three different users(admin, convener an committee members)
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=False)
    full_name = Column(String, nullable=False)
    role = Column(Enum(UserRole), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)#to indicate if current user stil part of admissions or not?
    created_at = Column(DateTime, default=datetime.now(timezone.utc), nullable=False)
 
    audit_logs = relationship("AuditLog", back_populates="user") # User entity and Auditlog entity are related. user.id FK in auditlog


class AuditLog(Base): #actions taken within ADMIT are stored here.
    __tablename__ = "audit_logs"
 
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
 
    action = Column(String, nullable=False)# comments on update that happened e.g., update_criteria,delete application, etc.
    entity_type = Column(String, nullable=False)# comments on which entity was affected? e.g., AdmissionCriteria, Applicant, etc.
    entity_id = Column(Integer, nullable=True)
    details = Column(JSON, nullable=True) # what changed, before/after
 
    timestamp = Column(DateTime, default=datetime.now(timezone.utc), nullable=False)
 
    user = relationship("User", back_populates="audit_logs")


class Program(Base):#Particular program that one is applying to. For now, only builfing around CS honours , others to be added in the future.
    __tablename__ = "programs"
 
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False) #e.g, CS Honours
    code = Column(String, unique=True, nullable=False)#particular course code.
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.now(timezone.utc), nullable=False)
 
    criteria = relationship("AdmissionCriteria", back_populates="program")
    applications = relationship("Application", back_populates="program")


class AdmissionCriteria(Base):
    __tablename__ = "admission_criteria"
 
    id = Column(Integer, primary_key=True, index=True)
    program_id = Column(Integer, ForeignKey("programs.id"), nullable=False)
    pathway = Column(Enum(ApplicantPathway), nullable=False)  # CSC05 or CSC06
 
    min_average = Column(Float, nullable=False)
    available_spaces = Column(Integer, nullable=False)
    weighting = Column(JSON, nullable=True)  # conveners descretion.
 
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)#to track which user did this update in the unlikely case its needed.
    updated_at = Column(DateTime, default=datetime.now(timezone.utc), onupdate=datetime.now(timezone.utc))
 
    program = relationship("Program", back_populates="criteria")
 
    __table_args__ = (
        UniqueConstraint("program_id", "pathway", name="uq_criteria_program_pathway"),
    )# You cannot have two admission-criteria records with the same program_id and pathway combination.


class Applicant(Base): #record of prospective student.
    __tablename__ = "applicants"
 
    id = Column(Integer, primary_key=True, index=True)
    student_number = Column(String, unique=True, nullable=False, index=True)
    first_name = Column(String, nullable=False)
    last_name = Column(String, nullable=False)
    email = Column(String, nullable=True)
 
    pathway = Column(Enum(ApplicantPathway), nullable=False)
    average_score = Column(Float, nullable=True)
    institution = Column(String, nullable=True) # for external applicants
 
    created_at = Column(DateTime, default=datetime.now(timezone.utc), nullable=False)
 
    applications = relationship("Application", back_populates="applicant")
 
    __table_args__ = (
        UniqueConstraint("student_number", name="uq_applicant_student_number"),
    )#No two applicants can share a student number.


class InstitutionEquivalency(Base):#Used to have a baseline for external applicants 
    __tablename__ = "institution_equivalencies"
 
    id = Column(Integer, primary_key=True, index=True)
    institution_name = Column(String, nullable=False)
    adjustment_factor = Column(Float, nullable=False)
 
    __table_args__ = (
        UniqueConstraint("institution_name", name="uq_institution_name"),
    )#only one external institution considered. 


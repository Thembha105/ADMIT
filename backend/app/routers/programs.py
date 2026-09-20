"""
app/routers/programs.py

Program endpoints: create/list/view/update degree programmes.
program_service already had full CRUD built (its own docstring flagged that
create/update might go unused while the project is scoped to one active
programme) — this router is what actually exposes that over HTTP, which
previously nothing did.

Create/update are admin-only ("manage_programs"); viewing is open to any
authenticated user with "view_all" (every role has it), since Criteria,
Applicants, and Decisions pages all need to read the program list to
populate filters/selectors even for non-admin roles.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.services import program_service
from app.schemas.program import ProgramCreate, ProgramResponse

# ADDED: matches the pattern already in imports.py — see the except blocks
# below for why raw exception text no longer reaches the client.
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/programs", tags=["programs"])


@router.get("/", response_model=list[ProgramResponse])
def list_programs(
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
    active_only: bool = Query(False),
):
    return program_service.list_programs(db, active_only=active_only)


@router.get("/{program_id}", response_model=ProgramResponse)
def get_program(
    program_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("view_all")),
):
    program = program_service.get_program(db, program_id)
    if not program:
        raise HTTPException(status_code=404, detail="Program not found")
    return program


@router.post("/", response_model=ProgramResponse, status_code=status.HTTP_201_CREATED)
def create_program(
    data: ProgramCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("manage_programs")),
):
    """
    Body:
    { "name": "CS Honours", "code": "CSC3003S", "convener_id": null, "is_active": true }
    """
    try:
        program = program_service.create_program(
            db=db, name=data.name, code=data.code, convener_id=data.convener_id,
            is_active=data.is_active, created_by=current_user.id,
        )
        db.commit()
        return program
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("Program creation failed (code=%s)", data.code)
        raise HTTPException(
            status_code=500,
            detail="Could not create the program. Please try again.",
        )


@router.patch("/{program_id}", response_model=ProgramResponse)
def update_program(
    program_id: int,
    data: ProgramCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("manage_programs")),
):
    """
    Partial-in-spirit despite taking the full ProgramCreate shape — matches
    ProgramCreate's own field set (name/code/convener_id/is_active) since this
    is also the endpoint that reassigns a program's convener (see
    program_service.update_program's docstring: convener reassignment happens
    here, there's no separate endpoint for it).
    """
    program = program_service.get_program(db, program_id)
    if not program:
        raise HTTPException(status_code=404, detail="Program not found")

    try:
        updates = data.model_dump()
        updated = program_service.update_program(db, program_id, updates, updated_by=current_user.id)
        db.commit()
        return updated
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        db.rollback()
        logger.exception("Program update failed (program_id=%s)", program_id)
        raise HTTPException(
            status_code=500,
            detail="Could not update the program. Please try again.",
        )
#Themba Shongwe
#SHNTHE021

"""
schemas/import_batch.py
 
Pydantic schema for ImportBatch - used by the Import page (results screen +
future import history view).
 
Deliberately NO ImportBatchCreate here, unlike every other schema file so far.
That's not an oversight - an ImportBatch is never built from a client-submitted
JSON body the way a Criteria or Decision is. It's constructed server-side, after
import_service.import_snapshot() finishes running, from the ImportResult it
returns (see import_service.py). The client only ever uploads files (multipart
form data, not this schema) and later reads back an ImportBatchResponse -
there's no "create" direction for this one at all.
"""
 
from datetime import datetime
from pydantic import BaseModel
 
 
class ImportBatchResponse(BaseModel):
    """
    What the API sends back after an import completes (or when listing past
    imports for the history view). Mirrors import_service.ImportResult, plus
    the bookkeeping fields (id, imported_by_id, imported_at) that only exist
    once the result has actually been persisted as a database row.
    """
    id: int  # server-assigned, never sent by the client
 
    imported_by_id: int  # FK to User - who ran this import
    program_id: int  # FK to Program - which program this import was for
 
    # What was uploaded / detected - lists of strings, e.g.
    # ["ASR_October_2022.xlsx:ASR (asr)", "workbook.xlsx:UCTMarks (uct_marks)"]
    filenames: list[str]
    sheets_detected: list[str] | None = None
    unrecognized_sheets: list[str] | None = None  # surfaced to the admin, not silently dropped (see import_service.py)
 
    # Outcome counts - mirrors import_service.ImportResult field-for-field
    applicants_created: int
    applicants_updated: int
    applications_created: int
    marks_created: int
    marks_updated: int
    rows_skipped: int
    rows_not_cs_honours: int = 0  # ADDED: ASR rows for other programmes (not CSC05/CSC06), ignored
    flagged_count: int  # count of deduplicate() flags raised (e.g. applied to both CSC05 and CSC06)
 
    imported_at: datetime  # when this import ran
 
    class Config:
        from_attributes = True  # lets this be built straight from a SQLAlchemy ImportBatch row
 
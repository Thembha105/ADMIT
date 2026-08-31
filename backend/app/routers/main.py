"""
app/main.py

FastAPI application entry point.
Wires all routers together, configures middleware, and starts the server.

Routers:
- auth: Login/token endpoints
- applicants: Applicant CRUD
- marks: Mark import/entry/verification
- criteria: Threshold management
- decisions: Decision view/create/export
- audit: Audit log queries
- imports: ASR batch imports
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

# Import all routers
from app.routers import (
    auth,
    applicants,
    marks,
    criteria,
    decisions,
    audit,
    imports,
)

# Initialize FastAPI app
app = FastAPI(
    title="ADMIT",
    version="1.0.0",
    description="Departmental Admissions Management System (CS Honours, UCT)",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

# ════════════════════════════════════════════════════════════════════════════
# MIDDLEWARE CONFIGURATION
# ════════════════════════════════════════════════════════════════════════════

# CORS: Allow frontend to call backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",      # React dev server
        "http://localhost:5173",      # Vite dev server
        "https://admit.uct.ac.za",    # Production domain
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Trusted Host: Security against HTTP Host header attacks
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[
        "localhost",
        "127.0.0.1",
        "admit.uct.ac.za",
    ],
)

# ════════════════════════════════════════════════════════════════════════════
# ROUTE REGISTRATION
# ════════════════════════════════════════════════════════════════════════════

# Authentication
app.include_router(auth.router)

# Applicant Management
app.include_router(applicants.router)

# Mark Management (UCT + External)
app.include_router(marks.router)

# Admission Criteria (Thresholds)
app.include_router(criteria.router)

# Admission Decisions (Voting + Export)
app.include_router(decisions.router)

# Audit Trail (Compliance + History)
app.include_router(audit.router)

# Batch Imports (ASR Data)
app.include_router(imports.router)

# ════════════════════════════════════════════════════════════════════════════
# HEALTH CHECK ENDPOINT
# ════════════════════════════════════════════════════════════════════════════

@app.get("/api/health")
def health_check():
    """
    Simple health check endpoint.
    Used by load balancers and monitoring systems.
    """
    return {"status": "ok", "service": "ADMIT"}


# ════════════════════════════════════════════════════════════════════════════
# ROOT ENDPOINT
# ════════════════════════════════════════════════════════════════════════════

@app.get("/")
def root():
    """
    Root endpoint — redirects to API documentation.
    """
    return {
        "message": "Welcome to ADMIT",
        "version": "1.0.0",
        "docs": "/api/docs",
        "openapi": "/api/openapi.json",
    }


# ════════════════════════════════════════════════════════════════════════════
# SERVER STARTUP / SHUTDOWN
# ════════════════════════════════════════════════════════════════════════════

@app.on_event("startup")
async def startup_event():
    """
    Tasks to run when server starts.
    Examples: initialize connections, load config, etc.
    """
    print("🚀 ADMIT server starting...")
    # Add startup logic here if needed
    pass


@app.on_event("shutdown")
async def shutdown_event():
    """
    Tasks to run when server shuts down gracefully.
    Examples: close DB connections, cleanup, etc.
    """
    print("🛑 ADMIT server shutting down...")
    # Add shutdown logic here if needed
    pass


# ════════════════════════════════════════════════════════════════════════════
# RUN SERVER
# ════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import uvicorn
    
    # Run with: python -m app.main
    # Or: uvicorn app.main:app --reload
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,  # Hot reload for development
        log_level="info",
    )

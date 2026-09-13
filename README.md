# ADMIT — Postgraduate Admissions Management System

A Postgraduate Admissions Management System that automates admissions processing for a single academic programme, with support for extending to additional programmes.

Built for **CSC3003S (Capstone)**, 2026 — client: **Jan Buys / UCT Computer Science Department**.

---

## Team — TLT-ADMITANCE

| Name | Student Number | Focus area |
|---|---|---|
| Themba Shongwe | SHNTHE021 | Database schema, data import/updates |
| Thembha Hlungwani | HLNTHE010 | Criteria engine, customization, testing |
| Liyema Fihla | FHLLIY001 | Frontend, role-based access, UX |

---

## About

Admissions data currently lives across multiple spreadsheets, requiring manual consolidation and review. ADMIT centralises this into a single system that:

- Stores applicant, application, mark, and criteria data in one database
- Imports ASR spreadsheet exports directly, auto-detecting sheet types and applicant pathways
- Applies a **configurable admission criteria formula** per programme (no hardcoded thresholds)
- Automatically re-evaluates every application when a threshold changes
- Provides **role-based views** (admin, convener, committee member) so each user sees only what's relevant
- Logs every field-level change to an audit trail

---

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2.0, Alembic
- **Database:** PostgreSQL, hosted on Supabase
- **Frontend:** React 19, TypeScript, Vite
- **Auth:** JWT (python-jose), bcrypt password hashing
- **Testing:** Vitest + React Testing Library (frontend)
- **Spreadsheet handling:** openpyxl

---

## Project Structure

The frontend lives at the **repository root**; the backend is in `backend/`.

```
ADMIT/
├── backend/
│   ├── app/
│   │   ├── main.py             # FastAPI app, CORS, router registration
│   │   ├── database.py         # Engine, SessionLocal, Base, get_db
│   │   ├── dependencies.py     # JWT auth, require_permission()
│   │   ├── models.py           # All SQLAlchemy models (authoritative schema)
│   │   ├── routers/            # HTTP layer — auth, applicants, marks,
│   │   │                       #   criteria, decisions, imports, users,
│   │   │                       #   programs, audit, stats
│   │   ├── services/           # Business logic — one per domain
│   │   └── schemas/            # Pydantic request/response models
│   ├── alembic/                # Database migrations
│   ├── alembic.ini
│   └── requirements.txt
├── src/                        # Frontend (React + TypeScript)
│   ├── api/client.ts           # Single API layer — all backend calls go here
│   ├── components/Sidebar.tsx
│   ├── pages/                  # Login, Dashboard, Applicants,
│   │                           #   ApplicantDetails, ASRImport,
│   │                           #   Criteria, Decisions
│   ├── types.ts                # Role type + permission helpers
│   └── App.tsx                 # Routes and route guards
├── docs/
├── index.html
├── package.json
└── vite.config.ts
```

### Architecture conventions

These hold across the whole backend — worth knowing before adding code:

- **Routers own transactions.** Services never call `db.commit()`; the router commits on success and rolls back in its `except` block.
- **`ValueError` from a service means "bad input"** → the router turns it into a 400. Anything else is a 500.
- **Permissions, not roles.** Endpoints use `Depends(require_permission("action"))`, with the role→permission map living in one place (`user_service.PERMISSIONS`).
- **`models.py` is authoritative** over the ER diagram, which is stale.
- **Bulk queries, not per-row queries.** The database is remote (~200ms round-trip), so per-row lookups in a loop are a serious performance trap — see `docs/MANUAL_TESTING_LOG.md` Test 12.

---

## Getting Started

### Prerequisites

- Python 3.11+
- Node.js 18+
- Access to the project's Supabase database (no local PostgreSQL install needed)

### Backend setup

```bash
cd backend
pip install -r requirements.txt
```

Create `backend/.env`:

```
DATABASE_URL=postgresql://<user>:<password>@<host>:5432/postgres
SECRET_KEY=<long random string>
ACCESS_TOKEN_EXPIRE_HOURS=8
```

Generate a `SECRET_KEY` with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Apply migrations, then run:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

Backend runs on `http://localhost:8000`. Interactive API docs at `http://localhost:8000/api/docs`.

### Frontend setup

From the repository root (not `backend/`):

```bash
npm install
npm run dev
```

Frontend runs on `http://localhost:5173`.

Optionally create a `.env` at the repo root:

```
VITE_API_URL=http://localhost:8000/api
```

This is the default if omitted, so it's only needed when pointing at a different backend.

### Running both

Both servers must run simultaneously, in separate terminals. The backend must be running before the frontend can log in.

### Test accounts

| Username | Password | Role |
|---|---|---|
| `admin` | `ChangeMe123!` | admin |
| `test_convener` | `TestConvener123!` | convener |
| `test_committee` | `TestCommittee123!` | committee_member |

Login is by **username**, not email. These are development placeholders and should not exist in any deployed instance.

### First-run setup

A **Programme** must exist before applicants can be imported — it's the container everything else is filed under. Create one via `POST /api/programs/` as an admin, or through the API docs at `/api/docs`.

### Frontend tests

```bash
npm test
```

---

## Implementation Status

Honest snapshot of what's connected to the real backend versus still running on placeholder data.

### Wired to the backend

| Feature | Notes |
|---|---|
| Login / auth | Real JWT for all three roles, role-based route guards |
| ASR Import | Multi-sheet detection, pathway auto-detection, dedup flagging, import history |
| Applicants list | Real data with computed averages, search, filter, sort |
| Dashboard | Live aggregate statistics |
| User management | Admin-only account creation (API only, no UI yet) |
| Programmes | Full CRUD (API only, no UI yet) |
| Criteria | Full CRUD **on the backend**, including automatic re-evaluation of all applications when a threshold changes |
| Marks | Import, per-mark verification, bulk verification |
| Audit trail | Field-level logging on every write; query/statistics/export endpoints |

### Still on placeholder data

| Page | Blocked on |
|---|---|
| `Criteria.tsx` | Open design question — frontend splits thresholds by CSC05/CSC06 pathway, backend stores one threshold pair per programme |
| `Decisions.tsx` | Open design question — decision vocabulary granularity |
| `ApplicantDetails.tsx` | Open design question — committee voting model |

> **Note:** `Criteria.tsx` currently shows a "saved successfully" message without saving anything to the backend. This is a known limitation of the unwired page, not a working feature.

### Open design questions

These need a team/client decision before the remaining pages can be completed. They are variations of one underlying question: *how does an application move through the system, and who moves it?*

1. **Committee voting** — the UI models three structured per-member votes; the backend stores a single free-text `decision_reason`. Change the UI, or the schema?
2. **Criteria per pathway** — does the client need different admission standards for internal (CSC05) versus external (CSC06) applicants? If not, the frontend collapses to one threshold pair and works against the existing backend today. If so, it requires a schema change, a migration, and a rethink of how recalculation works.
3. **Decision vocabulary** — "Firm Offer" / "Conditional Offer" in the UI versus the backend's four-value `DecisionStatus` enum.
4. **`Application.status`** — nothing currently advances it, so every application stays at `applied` and `decision_pending` is unreachable. Is it redundant with the decisions table, or a distinct workflow stage something should be setting?
5. **Mark verification** — the system requires marks to be verified before they affect rankings, but provides no transcript upload or viewer to verify them against. Should transcript upload be added, or is verification an import-level sign-off?

---

## Documentation

- `docs/MANUAL_TESTING_LOG.md` — running record of manual and integration testing: what was fixed, what was run to verify it, and what the result was
- `docs/Capstone_2026_Assignment_1.docx` — backlog, risk analysis, non-backlog work items

---

## Branching & Workflow

- `main` — stable, working code only
- `dev` — integration branch for in-progress work
- Feature branches: `feature/<short-description>` (e.g. `feature/criteria-engine`)
- Open a merge request into `dev`, reviewed by another team member before merging
- `main` is protected — no direct pushes or force-pushes

---

## Sprint

2/3-week sprint. See `docs/Capstone_2026_Assignment_1.docx` for the full backlog, risk analysis, and non-backlog work items.

---

## Client

**Jan Buys / UCT Computer Science Department**

---

## License

Academic project — CSC3003S, University of Cape Town. Not licensed for external use.
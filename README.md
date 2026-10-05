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
- Imports ASR exports (`.xlsx`, `.xls` or `.csv`), auto-detecting sheet types and applicant pathways
- Applies a **configurable admission criteria formula** per pathway (CSC05 / CSC06), with no hardcoded thresholds
- Automatically re-evaluates every application on a pathway when its thresholds change
- Lets the committee vote on borderline applicants and the convener record the final decision
- Exports decisions in ASR's own format and flags where the faculty's records disagree
- Provides **role-based views** (admin, convener, committee member) so each user sees only what's relevant
- Logs every field-level change to an audit trail

---

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2.0, Alembic
- **Database:** PostgreSQL, hosted on Supabase
- **Frontend:** React 19, TypeScript, Vite
- **Auth:** JWT (python-jose), bcrypt password hashing
- **Testing:** pytest (backend); Vitest + React Testing Library (frontend)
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
│   ├── tests/                  # pytest suite (services, routers, imports, security)
│   ├── generate_test_report.py # Runs pytest, writes a Markdown report
│   ├── alembic/                # Database migrations
│   ├── alembic.ini
│   └── requirements.txt
├── src/                        # Frontend (React + TypeScript)
│   ├── api/client.ts           # Single API layer — all backend calls go here
│   ├── components/Sidebar.tsx
│   ├── pages/                  # Login, Dashboard, Applicants,
│   │                           #   ApplicantDetails, ASRImport, Marks,
│   │                           #   Criteria, Decisions (+ *.test.tsx)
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
- **`models.py` defines the schema.** The ER diagram is up to date with it; if the two ever disagree, `models.py` wins.
- **Bulk queries, not per-row queries.** The database is remote (~200ms round-trip), so per-row lookups in a loop are a serious performance trap — see `docs/MANUAL_TESTING_LOG.md` Test 12.
- **One decision row per application.** Recalculating after a threshold change updates that row in place rather than adding a new one.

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

A **Programme** must exist before applicants can be imported — it's the container everything else is filed under. ASR Import shows "No programme found" until one exists. Create one via `POST /api/programs/` as an admin.

The Authorize button in `/api/docs` may not accept this API's JSON login (the docs declare an OAuth2 form flow; `/auth/login` takes a JSON body). If it fails, log in directly and send the token yourself:

```bash
curl -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"ChangeMe123!"}'
```

The frontend is unaffected — it builds the `Authorization` header itself.

---

## Testing

### Backend

```bash
cd backend
pytest
```

To run pytest and write a Markdown report in one step:

```bash
python generate_test_report.py                          # writes TEST_REPORT.md
python generate_test_report.py -o docs/TEST_REPORT.md   # custom output path
python generate_test_report.py -- tests/test_criteria_service.py   # subset
```

The exit code mirrors pytest's. Coverage includes `test_import_service.py` (row validation, dedup, one bad row not blocking the rest), `test_upload_file_types.py` (`.xlsx`/`.csv` accepted, other types and unrecognised CSVs rejected), `test_criteria_service.py` (threshold bounds, reclassification after a threshold change), `test_ranking_service.py` (accept/borderline/reject boundaries), `test_decision_service.py`, `test_applicant_service.py` (including audit logging), `test_router_validation.py` and `test_sql_injection.py` (injection payloads through login, search and create paths).

### Frontend

```bash
npm test          # or: npx vitest run
```

Tests sit next to the pages they cover and mock `apiFetch`, except `Decisions` and `Marks`, which stub the global `fetch` and run through the real `client.ts`. Covered: Login (incl. 401/403/network errors), Dashboard, Applicants, ApplicantDetails (classification, voting gate, convener decision), ASRImport (file-type validation), Criteria (threshold validation, POST vs PATCH), Decisions (filters, export, mismatches) and Marks, plus the logout/route-guard flow.

### Manual testing

See `docs/MANUAL_TESTING_LOG.md`.

---

## Implementation Status

Snapshot of what is connected to the real backend.

### Wired to the backend

| Feature | Notes |
|---|---|
| Login / auth | Real JWT for all three roles, role-based route guards. Role is stored so a refresh keeps the session; logout clears both token and role |
| ASR Import | Accepts `.xlsx`, `.xls`, `.csv`; sheet type detected from headers; CSC05/CSC06 pathway detected per row; rows for other programmes counted, not imported; unrecognised sheets listed; dedup flagging; import history |
| Applicants list | Real data with computed averages, search, filter (status, plan, decision), sort |
| Applicant details | Marks, classification against the pathway's thresholds, committee votes (one per member, not changeable), convener decision, final decision |
| Marks | Grid entry for the four course marks. UCT applicants are ranked on the best 3 of 4 |
| Criteria | Thresholds set per pathway (CSC05 / CSC06); accept ≤ 100, reject ≥ 50, accept > reject; partial updates; every application on the pathway re-evaluated on save; live accept/borderline/reject counts. Edited by the convener; other roles view only |
| Decisions | Table built from the ASR export rows; filters; "only new" on by default; mismatches against the faculty's records; export and download (admin only) |
| Dashboard | Live aggregate statistics |
| User management | Admin-only account creation (API only, no UI yet) |
| Programmes | Full CRUD (API only, no UI yet) |
| Audit trail | Field-level logging on every write; query/statistics/export endpoints |

### Design decisions

| Question | Decision |
|---|---|
| Committee voting | One vote per member, stored per voter; the result is recorded as a `committee_vote` decision |
| Criteria per pathway | Separate thresholds for CSC05 and CSC06 |
| Decision vocabulary | ASR's own wording (e.g. "Conditional Offer: Change application from CSC05 to CSC06") stored as `decision_status`, with a `decision_type` (`committee_vote` / `convener_decision`) |
| Mark verification | Marks are verified when created — there is no transcript upload to verify against. The verify endpoints remain for flagging or rejecting a specific bad mark |

### Still open

- **`Application.status`** — the list filters on `applied`, `reviewed` and `ready_to_register`. Confirm what advances an application between them, and whether any status is unreachable.

### Known gaps

- **No session blocklist.** Tokens are stateless JWTs; logging out clears the browser's copy, but a token already issued stays valid until it expires.
- HTTPS is not enforced yet (deployment).
- No rate limiting on login.
- No upload size limit on import.
- No row-level security on the database.
- Concurrent edits are last-write-wins; not tested under multiple users.
- Per-role navigation and live multi-session criteria updates have not been checked in a browser.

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
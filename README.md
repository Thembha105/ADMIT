# ADMIT — Postgraduate Admissions Management System

A Postgraduate Admissions Management System that automates admissions processing for a single academic programme, with support for extending to additional programmes.

Built for **CSC3003S (Capstone)**, 2026 — client: **Jan Buys**.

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

- Stores applicant, course, and criteria data in one database
- Applies a **configurable admission criteria formula** per course (no hardcoded thresholds)
- Handles the qualifiers-exceed-spaces edge case via a defined ranking/cut-off rule
- Supports incremental updates as new data arrives from faculty/administration
- Provides **role-based views** (admin, convener, committee) so each user sees only what's relevant to them
- Logs all changes to an audit trail

## Tech Stack

> **Note:** The stack below is our current direction, not finalised. Languages, frameworks, and other prerequisites may change as the project develops and are subject to team/client/supervisor discussion. This README will be updated if anything changes.

- **Backend:** Python, Django + Django REST Framework
- **Database:** PostgreSQL
- **Frontend:** React
- **Data import:** pandas / openpyxl

## Getting Started

### Prerequisites

- Python 3.11+
- Node.js 18+
- PostgreSQL 14+

### Backend setup

```bash
cd backend
python -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Create a .env file (see Environment Variables below)

python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

### Frontend setup

```bash
cd frontend
npm install
npm start
```

### Environment Variables

Create a `.env` file in `backend/` with:

```
SECRET_KEY=your-secret-key
DEBUG=True
DATABASE_URL=postgres://user:password@localhost:5432/admit_db
ALLOWED_HOSTS=localhost,127.0.0.1
```

## Project Structure

```
ADMIT/
├── backend/
│   ├── admit/            # Django project settings
│   ├── applicants/        # Applicant & course models, import logic
│   ├── criteria/          # Configurable admission criteria engine
│   ├── accounts/          # Auth & role-based access
│   └── manage.py
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   └── App.jsx
│   └── package.json
├── docs/
│   └── Capstone_2026_Assignment_1.docx
└── README.md
```

## Running Tests

```bash
# Backend
cd backend
python manage.py test

# Frontend
cd frontend
npm test
```

## Branching & Workflow

- `main` — stable, working code only
- `dev` — integration branch for in-progress work
- Feature branches: `feature/<short-description>` (e.g. `feature/criteria-engine`)
- Open a merge request into `dev`, get it reviewed by another team member before merging
- `main` is protected — no direct pushes or force-pushes (see Risk: loss of codebase)

## Sprint Cadence

2/3-week sprint. See `docs/Capstone_2026_Assignment_1.docx` for the full backlog, risk analysis, and non-backlog work items.

## Client

**Jan Buys** — jan.buys@uct.ac.za

## License

Academic project — CSC3003S, University of Cape Town. Not licensed for external use.
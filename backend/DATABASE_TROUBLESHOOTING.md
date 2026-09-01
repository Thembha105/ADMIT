# ADMIT Backend — Database Setup Troubleshooting Guide

This guide documents the real issues encountered while setting up the ADMIT
backend database (PostgreSQL via Supabase + Alembic) on Windows, and how to
fix them. If you hit any of these errors, find the matching section below.

---

## Overview: What "success" looks like

When everything is working, running:
```bash
alembic upgrade head
```
should print something like:
```
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> <revision_id>, initial schema
```

That **third line** is the one that actually matters — it means tables got
created. If you only ever see the first two lines and nothing else, your
migration did NOT run (see "Silent no-op" section below).

---

## Issue 1: pip fails to install `openpyxl` — "no matching distribution"

**Symptom:**
```
ERROR: Could not find a version that satisfies the requirement openpyxl==3.10.0
```

**Cause:** Typo in `requirements.txt` — `openpyxl` never had a `3.10.0`
release (openpyxl's versioning tops out around `3.1.x`).

**Fix:** Change the pin in `requirements.txt` to:
```
openpyxl==3.1.5
```

---

## Issue 2: pip tries to compile packages from source (Rust/C++ errors)

**Symptom:**
```
error: could not compile `num-traits` (build script) due to 1 previous error
maturin failed
...
ERROR: Failed building wheel for pydantic-core
```
or
```
error: linking with `link.exe` failed: exit code: 1
note: you may need to install Visual Studio build tools with the "C++ build tools" workload
```

**Cause:** `pydantic-core` (and sometimes `psycopg2-binary`) are compiled
packages. Pip normally downloads a **pre-built wheel** so no compilation is
needed — but if you're on a Python version that doesn't have a pre-built
wheel for the pinned package version, pip falls back to compiling from
source. This requires Rust + a C++ linker, which most machines don't have
configured.

**Most common root cause:** you're running the install in the wrong Python
environment — e.g. Anaconda's `base` environment, which may be on a newer
Python version (3.13) than the pinned packages support (they were built for
Python 3.10).

**Fix — use a dedicated conda environment on Python 3.10:**
```bash
conda create -n admit python=3.10
conda activate admit
```
Your terminal prompt should now show `(admit)` at the start, not `(base)`.

Then install packages **inside that environment**:
```bash
pip install -r requirements.txt
```

**Always double-check your prompt shows `(admit)`, not `(base)`, before
running any pip, alembic, or uvicorn command.** If you close and reopen
your terminal, you must run `conda activate admit` again — it does not
stay active automatically.

**If some packages aren't available via conda's default channel**, e.g.:
```
PackagesNotFoundInChannelsError: The following packages are not available from current channels:
  - slowapi
```
Just install that one package with pip instead — this is fine, and does
not require any extra flags:
```bash
pip install slowapi
```

---

## Issue 3: `ModuleNotFoundError: No module named 'dotenv'` (or any other module)

**Symptom:** Alembic or the app crashes complaining a module isn't
installed, even though you *just* installed it.

**Cause:** You're running the command in a different environment than the
one you installed packages into. Common cause: you installed packages in
**WSL** (Windows Subsystem for Linux) but are running the command in
**Windows PowerShell**, or vice versa — these are two completely separate
Python installations that don't share packages.

**Fix:** Pick ONE environment and stay in it for the whole project. We
recommend **Windows PowerShell with a conda environment** (not WSL), since
that's what these instructions assume throughout.

```bash
# In Windows PowerShell:
cd "path\to\Backend"
conda activate admit
pip install -r requirements.txt
```

---

## Issue 4: `could not translate host name "db.xxxxx.supabase.co"`

**Symptom:**
```
psycopg2.OperationalError: could not translate host name "db.xxxxxxxxx.supabase.co" to address: Name or service not known
```

**Cause:** This is a **DNS resolution failure**, not a password issue.
Supabase's direct-connection hostname (`db.<project>.supabase.co`) resolves
**IPv6-only** for many projects. If your network/ISP doesn't have working
IPv6 connectivity, that hostname will never resolve — no matter how many
times you retry, and regardless of whether your password is correct.

**Fix — use the Connection Pooler instead of Direct Connection:**

1. Go to Supabase dashboard → your project → **Connect** button (top right)
2. Click the **"Direct connection"** tab
3. Look for a toggle/dropdown for pooler mode — switch it to
   **Session pooler**
4. Copy the new connection string. It will look structurally different
   from the direct connection string:
   ```
   postgresql://postgres.<project_ref>:<password>@aws-<n>-<region>.pooler.supabase.com:5432/postgres
   ```
   Key differences from the direct connection string:
   - Host is `aws-<n>-<region>.pooler.supabase.com`, NOT `db.<project>.supabase.co`
   - Username is `postgres.<project_ref>` (with your project ref appended),
     NOT just `postgres`

5. Update `DATABASE_URL` in your `.env` file with this new string.

The pooler hostname resolves over standard IPv4 DNS, which sidesteps the
IPv6 dependency entirely.

---

## Issue 5: `FATAL: password authentication failed for user "postgres"`

**Symptom:**
```
psycopg2.OperationalError: connection to server at "aws-1-xx-xxxx-x.pooler.supabase.com" ... failed: FATAL:  password authentication failed for user "postgres"
```

**Cause (most common):** When using the **pooler** connection, the
username must include your project ref — `postgres.<project_ref>` — not
just `postgres`. If you copied your password over from a direct-connection
string but kept the username as plain `postgres`, authentication will fail
even though the password itself is correct.

**Fix:** Make sure your `DATABASE_URL` username segment looks like:
```
postgresql://postgres.<project_ref>:<password>@aws-<n>-<region>.pooler.supabase.com:5432/postgres
```
NOT:
```
postgresql://postgres:<password>@aws-<n>-<region>.pooler.supabase.com:5432/postgres
```
(missing `.{project_ref}` after `postgres`)

**If the username is already correct and it still fails:** reset your
database password in Supabase (Settings → Database → Reset database
password), copy the new password immediately, and update `.env`. This
rules out any typo or stale/cached credential.

---

## Issue 6: `alembic upgrade head` runs but does nothing (silent no-op)

**Symptom:** Command only prints:
```
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
```
No error, no third line, no table creation. Checking `alembic current` and
`alembic history` also produce no output. Table Editor in Supabase shows
only an empty `alembic_version` table and nothing else.

**Cause:** There is no migration file inside `alembic/versions/` for
Alembic to run. `alembic upgrade head` isn't broken — it genuinely has
nothing to do, because no `<revision_id>_....py` file exists yet.

**Diagnose:** Confirm the versions folder is empty:
```bash
dir alembic\versions
```
If this returns no output (or the folder doesn't exist), that's the issue.

**Fix — generate the migration file from your models:**
```bash
alembic revision --autogenerate -m "initial schema"
```
This inspects `app/models.py`, compares it against the (empty) database,
and writes a new file into `alembic/versions/` containing the actual
`CREATE TABLE` statements.

Then run the upgrade again:
```bash
alembic upgrade head
```
This time you should see the third `Running upgrade -> ...` line, and your
tables will actually be created.

---

## Issue 7: `FileNotFoundError: ...alembic\script.py.mako`

**Symptom:** `alembic revision --autogenerate` gets through detecting all
your tables successfully, then fails right at the end:
```
Generating ...\alembic\versions\<hash>_initial_schema.py ...  FAILED
...
FileNotFoundError: [Errno 2] No such file or directory: '...\alembic\script.py.mako'
```

**Cause:** `script.py.mako` is a required Alembic template file (used to
generate the boilerplate of every new migration file). It normally lives
directly inside your `alembic/` folder, alongside `env.py`. If it's
missing — e.g. it wasn't included when the `alembic/` folder was first set
up or copied between machines — this step fails.

**Fix:** Create `alembic/script.py.mako` with this exact standard content:

```mako
"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

"""
from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

# revision identifiers, used by Alembic.
revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
```

Save it as exactly `script.py.mako` (not `.txt` — double check the
extension, some editors/downloads silently append `.txt`).

Then retry:
```bash
alembic revision --autogenerate -m "initial schema"
alembic upgrade head
```

---

## Quick reference: the full working sequence

Once all the above issues are resolved, this is the clean sequence to set
up the database from scratch on a new machine:

```bash
# 1. Create and activate a Python 3.10 conda environment
conda create -n admit python=3.10
conda activate admit

# 2. Navigate to the backend project root (where alembic.ini lives)
cd "path\to\Backend"

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create .env with DATABASE_URL (pooler format) and SECRET_KEY
#    — see .env.template / SETUP_ENV_AND_ALEMBIC.md for the format

# 5. Confirm alembic/script.py.mako exists — if not, create it
#    (see Issue 7 above)

# 6. Generate the initial migration (only needed once, or after model changes)
alembic revision --autogenerate -m "initial schema"

# 7. Apply the migration — this actually creates the tables
alembic upgrade head

# 8. Verify in Supabase Table Editor that all tables now exist
#    (users, programs, applicants, applications, marks, criteria,
#     admission_decisions, audit_logs, import_batches, etc.)
```

---

## General debugging tips

- **Always confirm which environment you're in** before running anything —
  check your terminal prompt shows `(admit)`, and you're in Windows
  PowerShell (not WSL) unless you've deliberately set up the whole project
  inside WSL instead.
- **"No error" is not the same as "it worked."** Alembic can complete
  silently without doing anything if there's no migration file to run —
  always check the actual output for the `Running upgrade -> ...` line, or
  verify directly in Supabase's Table Editor.
- **DNS/hostname errors mean the fix is in the connection string**, not the
  password. Password errors mean the fix is in the username/password
  segment of the connection string, not the host.
- When in doubt, paste the **full, exact terminal output** (not a
  paraphrase) when asking for help — the exact wording of these errors is
  what makes them diagnosable.

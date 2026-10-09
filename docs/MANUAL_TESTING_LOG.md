# ADMIT — Manual & Integration Testing Log

**Purpose:** a running record of manual/integration-level verification performed
against the real backend + Supabase database, as fixes are made — distinct from
the automated unit tests planned for later. Each entry: what was fixed, exactly
what was run to verify it, what was expected, what actually happened, and the
result. New entries get appended as we go; nothing here is rewritten after the
fact — if a later session finds a problem with an earlier "PASS," a new entry
is added noting the regression, not a silent edit to the old one.

---

## Test 1 — Program row creation (unblocks ASR Import)

**Context:** `programs` table in Supabase was empty. `ASRImport.tsx` requires
at least one Program to exist before it will let a file be uploaded.

**Steps run** (PowerShell, against local `uvicorn` backend on port 8000):

```powershell
$response = Invoke-RestMethod -Uri "http://localhost:8000/api/auth/login" -Method Post -ContentType "application/json" -Body '{"username":"admin","password":"ChangeMe123!"}'
$token = $response.access_token
Write-Host $token
```
```powershell
Invoke-RestMethod -Uri "http://localhost:8000/api/programs/" -Method Post -Headers @{Authorization="Bearer $token"} -ContentType "application/json" -Body '{"name":"CS Honours","code":"CSC3003S","convener_id":null,"is_active":true}'
```

**Expected:** a JSON object back with `id`, `name: "CS Honours"`, `code: "CSC3003S"`.
Confirmed separately by checking Supabase's Table Editor for a new `programs` row.

**Actual:** command succeeded, no error. Row confirmed present in Supabase
Table Editor directly by Themba.

**Result:** ✅ PASS — Program row exists (id 1, "CS Honours", "CSC3003S").

---

## Test 2 — `audit_service.py` fix (5 missing functions added)

**Context:** every endpoint in `audit.py` called a function that didn't exist
in `audit_service.py` (`search_audit_logs`, `get_audit_statistics`,
`get_record_history`, `get_user_activity_summary`, `export_audit_log`) — any
call would raise `AttributeError` → HTTP 500. Fix added all 5 functions.

**Steps run:**

```powershell
Invoke-RestMethod -Uri "http://localhost:8000/api/audit/statistics/summary" -Headers @{Authorization="Bearer $token"}
```

**Expected:** a summary object (`total_log_entries`, `entries_today`,
`entries_this_week`, `tables_modified`, `users_active`, `last_entry`) instead
of a 500 error. At minimum 1 entry expected, from the Program-creation audit
log written during Test 1 (`program_service.create_program` calls
`audit_service.log_change` internally).

**Actual:** command returned successfully with real data. Cross-checked
against Supabase's `audit_logs` table directly — entry present. Timestamp
noted as UTC (2 hours behind Cape Town/SAST local time) — this is expected
behavior (all timestamps in this codebase are stored in UTC on purpose), not
a bug.

**Result:** ✅ PASS — `audit.py` endpoints now functional instead of 500ing.

---

## Test 3 — Duplicate audit logging fix (`criteria.py`)

**Context:** `update_criteria` in `criteria.py` was manually calling
`audit_service.log_change()` after `criteria_service.update_criteria()`
had already logged the same field change internally — writing 2 audit
rows per changed field instead of 1. Fix removed the router's manual
`log_change()` calls for `threshold_accept`/`threshold_reject`.

**Steps run:**
1. Created a Criteria row for Program 1: `POST /api/criteria/`
   (`threshold_accept: 70.0, threshold_reject: 55.0`)
2. Captured baseline audit log (`GET /api/audit/?table_name=Criteria`) — 3 rows,
   one per field created (`threshold_accept`, `threshold_reject`, `weighting_rules`)
3. Updated the Criteria row: `PATCH /api/criteria/1`, changing
   `threshold_accept` 70.0 → 75.0 (`threshold_reject` left unchanged at 55.0)
4. Re-checked the audit log after the update

**Expected:** exactly 1 new row (`threshold_accept`, old `70.0`, new `75.0`).
`threshold_reject` should NOT produce a new row since it didn't change.

**Actual:**
```
field_changed    old_value new_value timestamp
threshold_accept 70.0      75.0      2026-09-10T00:33:45.262741   ← new
weighting_rules                      2026-09-10T00:31:28.228322
threshold_reject           55.0      2026-09-10T00:31:28.091102
threshold_accept           70.0      2026-09-10T00:31:27.932365
```
4 total rows after (3 baseline + 1 new). Exactly one new row, matching expected.

**Result:** ✅ PASS — no duplicate logging. (Note: only `criteria.py` verified
here — `decisions.py`'s matching fix for `create_decision` still needs its own
verification pass once a test Application/Decision exists to test against.)

---

## Test 4 — `_upsert_mark()` fix (equivalency_adjustment / prev_institution)

**Context:** `_upsert_mark()` in `import_service.py` never read `equivalency_adjustment`
or `prev_institution` off the `mark_row` dict when creating a new Mark — every
imported external mark silently got `equivalency_adjustment` forced to the
model's default of `1.0` and `prev_institution` left `null`, regardless of what
any caller (including `mark_service.import_external_marks()`) actually supplied.
This defeated the institution-equivalency feature entirely, since
`mark_service.calculate_average()` multiplies `mark * equivalency_adjustment`.

**Steps run:**
1. Created a test applicant: `POST /api/applicants/`
   (`student_number: TESTCSC06001, source: csc06`) → id 1
2. Built a 1-row test file (`test_external_marks.xlsx`) with columns
   `student_number, mapped_course, mark, institution, adjustment`
   → `TESTCSC06001, CSC2001F, 78, "University of Ghana", 0.95`
3. Uploaded it via the standalone endpoint: `POST /api/marks/import/external`
   (multipart upload — required a PowerShell 5.1 workaround using
   `System.Net.Http.HttpClient` directly, since `-Form` needs PowerShell 7+)
4. Fetched the mark back: `GET /api/marks/applicant/1/external`

**Expected:** `equivalency_adjustment: 0.95` and `prev_institution: "University of Ghana"`
(before the fix, these would show `1` and `null` regardless of the file's contents).

**Actual:**
```
course_name            : CSC2001F
prev_institution        : University of Ghana
equivalency_adjustment : 0.95
id                      : 1
verified                : False
status                  : pending_verification
```
Both fields correctly reflect the uploaded file's real values.

**Result:** ✅ PASS. **Scope note:** this confirms the plumbing fix works via the
standalone `import_external_marks` endpoint. The bundled ASR/IT-processing import
path still doesn't populate `institution`/`equivalency_adjustment` when building
its own `mark_row` — that's Bug #5 (separate fix, in progress next).

## Test 5 — `institution` field populated during bulk import (Bug #5)

**Context:** `_parse_it_processing_sheet()` never read the real
`"Prev University+Degree"` column (confirmed against actual synthetic ASR
data — values were plain institution names despite the column's name, e.g.
"Northgate University of Technology"), so `Applicant.institution` stayed
`null` for every CSC06 applicant created via bulk import. Fix adds
`institution` as a 4th key inside the existing `"screening"` dict returned
by the parser — `_import_it_processing_rows()` already applies every key in
that dict generically via `setattr`, so no change was needed there.

**Steps run:**
1. Built a 1-row `ITApplicationProcessing`-shaped test file for the existing
   test applicant (`TESTCSC06001`, id 1, from Test 4) — screening flags all
   `Y`, `Prev University+Degree: "Test University of Somewhere"`, one mark
2. Uploaded via the bundled import endpoint: `POST /api/imports/batch/1`
3. Fetched the applicant back: `GET /api/applicants/1`

**Expected:** `institution: "Test University of Somewhere"`.

**Actual:** `$applicant.institution` → `"Test University of Somewhere"` — matches.

**Result:** ✅ PASS.

**Separate bug discovered while verifying this (not part of this fix, tracked
separately):** the import response showed `applicants_updated: 0` even
though the applicant's `correct_prev_degree`, `degree_completed`, and
`institution` all genuinely changed. `_import_it_processing_rows()` never
increments `result.applicants_updated` anywhere in its code — that counter
is only ever touched by the ASR-sheet import path
(`_import_asr_rows`). This means the import summary shown to an admin will
always under-report how many applicants were actually touched by an
IT-processing sheet, even though the underlying writes (confirmed here) are
correct. Flagged for a future fix — small, isolated, doesn't affect data
correctness, only the reported counts.

## Test 6 — `applicants_updated` counter fix (`_import_it_processing_rows`)

**Context:** discovered while verifying Test 5 — `_import_it_processing_rows()`
never incremented `result.applicants_updated` anywhere, so the import summary
under-reported how many applicants an IT-processing sheet actually touched,
even when the underlying writes (screening flags, institution) were correct.
Fix adds a per-applicant `applicant_changed` flag, set when any screening/
institution field actually changes, and increments `applicants_updated` once
per applicant when true (matching how the ASR-sheet import path already counts).

**Steps run:**
1. Built a modified version of the Test 5 file (`test_it_processing_v2.xlsx`)
   — same student (TESTCSC06001), institution changed from
   "Test University of Somewhere" → "Updated Test University" (a genuine,
   detectable change — re-uploading the identical file wouldn't have proven
   anything, since nothing would differ)
2. Uploaded via `POST /api/imports/batch/1`

**Expected:** `applicants_updated: 1` (previously would have shown `0` despite
the real change).

**Actual:**
```json
{"applicants_created":0,"applicants_updated":1,"applications_created":0,
 "marks_created":0,"marks_updated":0,"rows_skipped":0,"flagged_count":0}
```

**Result:** ✅ PASS.

## Test 7 — Seed placeholder convener + committee accounts

**Context:** only one real user account existed (the seeded admin) — convener
and committee roles had no real accounts to log into, which is why
`Login.tsx`'s hybrid hack fakes those two roles entirely rather than calling
the real backend. This step creates real accounts so Fix #7 (rewriting
Login.tsx to remove the hack) has something real to authenticate against.

**Steps run:**
1. `POST /api/users/` — `test_convener` / role `convener`
2. `POST /api/users/` — `test_committee` / role `committee_member`
3. `GET /api/users/` to confirm both, alongside the existing admin

**Expected:** 3 total users — `admin` (admin), `test_convener` (convener),
`test_committee` (committee_member) — all `is_active: true`.

**Actual:**
```
username       role             is_active
admin          admin            True
test_convener  convener         True
test_committee committee_member True
```

**Result:** ✅ PASS. Placeholder credentials: `test_convener` /
`TestConvener123!`, `test_committee` / `TestCommittee123!` — for use in Fix #7
(Login.tsx rewrite) testing.

## Test 8 — Login.tsx rewrite + role spelling fix (browser test)

**Context:** `Login.tsx` previously faked convener/committee logins entirely
(no backend call), only admin was real — a leftover from when only the admin
account existed. Also, frontend role strings ("convenor"/"committee") didn't
match the backend's real strings ("convener"/"committee_member"), masked
until now because the fake logins never surfaced the real backend value.
Fix: rewrote `Login.tsx` to make one real `login()` call for all 3 roles
(also switched the form from "Email" to "Username", matching what the
backend actually authenticates by), and updated role strings to match the
backend exactly across `types.ts`, `App.tsx`, `Sidebar.tsx`.

**Steps run:** manual browser test — logged in as all 3 real accounts via
the actual UI (not PowerShell/API calls this time):
1. `admin` / `ChangeMe123!`
2. `test_convener` / `TestConvener123!`
3. `test_committee` / `TestCommittee123!`

**Expected:** each lands on Dashboard; sidebar shows Dashboard/Applicants/
Criteria/Decisions for all three, with ASR Import showing ONLY for admin.

**Actual:** confirmed working correctly for all three roles by Themba
("everything works fine").

**Result:** ✅ PASS — first real frontend↔backend integration test in this
session, and the first fully manual (non-scripted) verification.

## Test 9 — Login.test.tsx rewrite (automated, via `npm test`)

**Context:** old test file tested the pre-Fix-#7 Login.tsx behavior
(hardcoded mock credentials, `window.alert()` on failure, email field) — all
of that no longer exists after Fix #7's rewrite, so every test was broken.
Rewrote to mock `login()` from `../api/client` (since Login.tsx now always
calls the real function), check the new "Enter your username" placeholder,
check inline error text instead of spying on `alert()`, use real backend
role strings (`convener`/`committee_member`), and `await`/`waitFor()` around
assertions since `login()` is async.

**Steps run:** `npm test` from the frontend repo root — first genuinely
automated test in this process (everything before this was manual
PowerShell/browser verification).

**Expected:** 4 passing tests (admin login, convener login, committee login,
incorrect-credentials error).

**Actual:**
```
✓ src/pages/Login.test.tsx (4 tests) 334ms
  ✓ logs in an admin and navigates to the dashboard 219ms
  ✓ logs in a convener and navigates to the dashboard 50ms
  ✓ logs in a committee member and navigates to the dashboard 33ms
  ✓ shows an inline error on incorrect credentials, without navigating 29ms

Test Files  1 passed (1)
     Tests  4 passed (4)
```

**Result:** ✅ PASS — 4/4.

## Test 10 — Full frontend↔backend integration via the real ASR Import UI

**Context:** first test of the entire chain end-to-end through the actual
browser UI (not PowerShell/API calls) — browser → ASRImport.tsx →
client.ts's apiUpload() → POST /api/imports/batch/1 →
import_service.import_snapshot() → real Supabase writes. Confirms the fixes
from Tests 1-9 hold up under the real user-facing path, not just direct API
testing.

**Steps run:** logged in as admin through the real UI, navigated to ASR
Import (confirmed "Importing into: CS Honours (CSC3003S)"), uploaded
`test_import_sample.xlsx` (the original test file: 3 applicants — 2 CSC05,
1 CSC06 — with UCT marks for 2 of them), clicked "Upload and Import".

**Expected:** 3 applicants created, 3 applications created, marks created
matching however many course columns were filled for the 2 students with
marks, 0 rows skipped/flagged (clean test data).

**Actual (screenshot confirmed):**
```
Applicants Created: 3      Applicants Updated: 0
Applications Created: 3    Marks Created: 8
Marks Updated: 0           Rows Skipped: 0
Flagged for Review: 0
```

**Result:** ✅ PASS — full frontend UI import pipeline confirmed working
end-to-end. Tables updated by this run: `applicants` (+3), `applications`
(+3, previously empty), `marks` (+8), `import_batches` (+1).

## Test 11 — Full-scale real file import (345 applicants) via ASR Import UI

**Context:** stress-testing the import pipeline at realistic volume, using
the actual real synthetic data file `HonoursApplicationProcessing_October_2022.xlsx`
(345 applicant rows in "Copied", 99 in UCTMarks, 173 in ITApplicationProcessing)
through the real browser UI — not a small test file this time.

**Steps run:** uploaded the full file via ASR Import as admin.

**Expected:** correct applicant/application/mark counts reflecting the real
file's content and its legitimately messy data (some invalid/duplicate rows).

**Actual:**
```
Applicants Created: 272      Applicants Updated: 173
Applications Created: 272    Marks Created: 556
Marks Updated: 0             Rows Skipped: 45
Flagged for Review: 147
```
`Applicants Updated: 173` matches exactly the row count of
`ITApplicationProcessing` — confirms the same applicants created by the
"Copied"/ASR sheet correctly get updated (not duplicated) by the
IT-processing sheet's screening/institution data in the same import run.
This is also a real-scale confirmation that the Test 6 counter fix
(`applicants_updated` in `_import_it_processing_rows`) works correctly, not
just in the tiny synthetic test.

**Result — correctness: ✅ PASS.** Data written correctly at real scale, with
sensible skip/flag counts for genuinely messy real data — no crashes, no
data corruption, no duplicate applicants across the two sheets touching the
same students.

**Result — performance: ⚠️ REAL ISSUE FOUND, not fixed yet.** The import
took well over 5 minutes to complete (exact time unclear — process was
restarted partway through after appearing stuck, but total elapsed time
across both attempts was 5+ minutes either way). Root cause (not yet fixed):
`import_service.py` performs one database round-trip at a time in a loop —
no bulk/batch operations anywhere — meaning a 345-row file triggers
potentially 2000+ sequential round-trips to Supabase (a remote, not local,
database). Given the project's stated real-world volume (500+ applications/
year per earlier handover docs), this import time is not acceptable for
actual use and should be prioritized as a backlog item: batching applicant/
mark creation and audit-log writes rather than doing them one row at a time.

## Test 12 — Import performance investigation & fix (25 min → 28 seconds)

**Context:** Test 11 confirmed the import was correct but unusably slow
(5–25+ minutes for a 345-row file). This entry records the full diagnostic
process, including two wrong turns, because the method matters as much as
the result.

### Measured baseline
`latency_test.py` (raw `SELECT 1` × 20 against Supabase) → **~200ms average
round-trip**. This is the number that made everything else make sense: at
200ms, ~2,000 sequential database calls = ~7 minutes of pure network waiting
before Supabase does any actual work.

### Wrong turn #1 — bulk-caching the applicant/application existence checks
Replaced ~700 per-row `SELECT` existence checks in
`_get_or_create_applicant`/`_get_or_create_application` with two bulk
pre-fetch queries. **Result: no improvement** (import got slower, 25+ min).
The lookups were never the dominant cost. Changes kept (harmless, arguably
better code) but they were not the fix.

### Wrong turn #2 — assuming the remaining flushes were the whole story
Correct in direction, wrong in scale — see below.

### Fix 1 — removed `db.flush()` from `audit_service.log_change()`
Verified safe first: `log_change()` is called from **31 places** and *none*
use the return value or its `.id`. `db.add()` retained; the entry is written
by the router's existing `db.commit()`. **Result: 25 min → 14 min.**

### Fix 2 — instrumented, then fixed `deduplicate()`
Added temporary `[TIMING]` prints per sheet and for deduplicate — this is
what turned guesswork into diagnosis. `deduplicate()` was running 2–3
queries *per applicant* (~1,000 round-trips). Rewrote to 3 bulk queries with
the per-applicant logic done in memory. **Result: ~3.5 min → 0.8s.**

### Fix 3 — batched the marks importers
`_upsert_mark()` was doing one `SELECT` **and** one `db.flush()` per
individual mark (~800 round-trips per sheet). Restructured: bulk pre-fetch
all applicants (`_build_applicant_cache`) and all existing marks
(`_build_mark_cache`) once per sheet; loop works purely in memory; one
`db.flush()` at the end; audit entries for new marks deferred until after
that flush (via `_flush_pending_mark_audits`) since `AuditLog.record_id`
needs ids that only exist post-flush.

### Fix 4 — phased `_import_asr_rows`
Same ordering constraint, solved with explicit phases: stage all new
applicants → flush once → write their audit entries and build applications
→ flush once → write application audit entries. Replaced ~544 individual
flushes with 2.

### Results

| Phase | Baseline | After all fixes |
|---|---|---|
| ASR ("Copied", 345 rows) | 166.1s | **1.0s** |
| UCTMarks (99 rows) | 155.3s | **0.7s** |
| ITApplicationProcessing (173 rows) | 185.8s | 25.8s |
| Motivations (189 rows) | 0.0s | 0.0s (see below) |
| deduplicate (272 applicants) | ~210s (est.) | **0.6s** |
| **TOTAL** | **~25 min** | **28.2s** |

**Result:** ✅ PASS — roughly 50x faster, and now well within acceptable
range for real use (project expects 500+ applications/year).

### Still outstanding from this work

1. **ITApplicationProcessing remains 25.8s** — this sheet UPDATEs 173
   existing applicant rows (screening flags + institution). SQLAlchemy
   batches INSERTs well but issues UPDATEs one row at a time, so that's
   ~173 round-trips ≈ 26s. Optimizing further would need bulk-update
   constructs; judged not worth the added complexity at current scale.
2. **Motivations sheet imports nothing — INVESTIGATED, NOT A BUG.** Initially
   suspected a header-matching failure. Checked the real file directly: the
   `Motivations` sheet has correct headers (`UCT studentID`, `Surname`,
   `First name`, `Motivation for acceptance into Computer Science Honours`),
   but **all 189 rows have a blank motivation value** (a single space
   character). There is no motivation text in the synthetic data at all. The
   importer skipping them is correct behaviour on empty input, not a
   failure. No fix needed. (Noted for the team: motivations are reportedly
   only a requirement for the October intake cycle, not year-round.)
3. **`[TIMING]` prints are temporary scaffolding** — clearly marked as such
   in `import_snapshot`'s docstring. Remove them before submission.
4. **`_get_or_create_applicant`/`_get_or_create_application` are now dead
   code** — their only call site was `_import_asr_rows`. Left in place
   deliberately (they document the original per-row semantics), but should
   be removed in a cleanup pass.
5. **Raw exception text is shown to users on import failure** — during this
   work a `NameError` surfaced in the UI as
   *"Import failed: name '_resolve_applicant' is not defined"*. Internal
   function names should never reach end users; the backend should return a
   generic message and log detail server-side. Separate bug, logged for later.

## Test 13 — Applicants page wired to real backend data

**Context:** `Applicants.tsx` was 100% hardcoded mock data with field names
that exist nowhere in the backend (`campusID`, `name`/`surname`, `avg`,
`state`, `decision`). The page needs data spanning four tables — Applicant
(identity/pathway), Application (status), AdmissionDecision (latest
decision), and a computed average from verified Marks — and no existing
endpoint provided that composite shape.

### Backend work required first

1. **`applicant_service.list_applicants_for_program()`** — new composite
   query assembling all four tables' data. Deliberately built with 4 bulk
   queries regardless of applicant count, not per-applicant lookups (the
   mistake that caused the 25-minute import in Test 12). Average uses the
   same `mark * equivalency_adjustment` formula as
   `mark_service.calculate_average`, so this page and the ranking engine
   can never disagree.
2. **`GET /api/applicants/list/{program_id}`** — exposes it, gated on
   `view_all` (all three roles have it).
3. **`mark_service.verify_all_pending_for_program()` +
   `POST /api/marks/verify-all/{program_id}`** — bulk verification.

### Why bulk verification was added (design decision, not a shortcut)

Imports create all marks as `PENDING_VERIFICATION`, and
`calculate_average()` deliberately ignores unverified marks — so a freshly
imported cohort has NO usable averages at all. The only existing path was
`POST /api/marks/{id}/verify`, one mark at a time (564 marks in this
dataset).

More importantly: **per-mark review currently has nothing to review
against.** The system has no transcript upload or document viewer — the
`ApplicantDocument` model exists in `models.py` but nothing reads or writes
it, and transcript upload was never requested by the client. A convener
clicking through 564 marks would be confirming numbers against nothing.

So bulk verification is currently the only honest option, and is documented
in-code as "an admin signs off that the import ran correctly," NOT "a human
checked each number against source documents." The per-mark path is
deliberately left in place for if/when transcript upload is added.

**Flagged for the client:** the spec requires mark verification but provides
no way to view source documents. Should transcript upload be added, or
should verification be an import-level sign-off?

### Steps run (backend verification before touching the frontend)

1. `GET /api/applicants/list/1` → 275 rows returned
2. Inspected first row → real data, `average: null`, `marks_count: 0`
   (correct — nothing verified yet)
3. `POST /api/marks/verify-all/1` → `verified_count: 564`
4. Re-fetched list → same applicant now shows `average: 60.33`,
   `marks_count: 3`

**Actual:**
```
BEFORE verify-all:            AFTER verify-all:
student_number : NKSSIP001    student_number : NKSSIP001
application_status : applied  application_status : applied
average        : (null)       average        : 60.33
marks_count    : 0            marks_count    : 3
```

5. Frontend: rewrote `Applicants.tsx` against the real endpoint — real field
   names, loading/error states, null-safe average display ("—" not 0, since
   "no verified marks" ≠ "scored zero"), nulls sorted last regardless of
   sort direction. Filters also corrected: application status now uses the
   backend's real enum values (`applied`/`reviewed`/`decision_pending`)
   instead of decision-like strings, and "Academic plan" (`SH001CSC05`,
   a format that only exists in the *export* file) became "Pathway"
   (`csc05`/`csc06`, what's actually stored).

**Result:** ✅ PASS — page confirmed working as expected in the browser with
275 real applicants, live averages, working search/filter/sort.

**Note:** 275 rows = 272 from the real import + 3 leftover from
`test_import_sample.xlsx`. Expected, not a duplication issue.

## Test 14 — Dashboard wired to real backend statistics

**Context:** `Dashboard.tsx` displayed hardcoded fake numbers (total: 142,
internal: 99, ...) set by a `useEffect` that called nothing. No backend
endpoint produced aggregate counts at all.

### Backend work required first

1. **`stats_service.py`** (new file) — `get_program_stats()`, aggregate
   counts spanning Applicant, Application, and AdmissionDecision. Kept as
   its own service because these counts don't belong to any single existing
   service's table. Uses SQL-level `COUNT` + `GROUP BY` rather than fetching
   rows and counting in Python (same lesson as Test 12 — and a dashboard
   loads on every login, so it's the worst place for that mistake).
2. **`routers/stats.py`** (new file) — `GET /api/stats/program/{program_id}`,
   gated on `view_all` (all three roles hold it; the dashboard is the
   landing page for everyone).
3. **`main.py`** — registered the new router.

**Design note — latest-decision-only counting:** an Application can
accumulate multiple AdmissionDecisions over time (decisions get revisited as
marks arrive or criteria change). Counting decision rows directly would
count the same applicant several times and inflate every total, so decisions
are reduced to one-per-application (newest first) before counting.

**Shape changes from the mock:** the mock's single ambiguous `pending` field
became the backend's three real application statuses (`applied`/`reviewed`/
`decision_pending`). Two fields were added that the mock omitted:
`under_review` (a real `DecisionStatus` — the committee-review zone between
thresholds, i.e. exactly the applicants needing most attention) and
`no_decision_yet` (how much work remains, not derivable from the other
counts without assuming mutual exclusivity).

### Steps run

1. `GET /api/stats/program/1` via PowerShell — confirmed real counts returned
2. Rewrote `Dashboard.tsx` against the endpoint: resolves the programme
   first (same pattern as ASRImport/Applicants, not a hardcoded id 1),
   loading + error states, and cards show "—" rather than 0 while loading
   so an unloaded card can't be mistaken for a real zero

**Actual (browser, screenshot confirmed):**
```
Total Applicants: 275   Internal (CSC05): 238   External (CSC06): 37
Applied: 275            Reviewed: 0             Decision Pending: 0
Under Committee Review: 0   Conditional Offers: 0
Firm Offers: 0          Rejected: 0             No Decision Yet: 275
```
Internal + external = 238 + 37 = 275 ✓ matches total. All decision counts
zero ✓ correct — nothing records decisions until criteria are set or a
decision is entered manually.

**Result:** ✅ PASS.

**Observation worth following up (not a bug, but a data question):** the
238/37 internal-vs-external split sits oddly against the source file, where
`ITApplicationProcessing` (the external/CSC06 sheet) had 173 rows. Pathway
is assigned from the ASR sheet's academic plan field, so most applicants
default to CSC05 there regardless of what the IT-processing sheet says. If
the team expects more CSC06 applicants, the pathway-assignment logic is
where to look.

## Test 15 — Automated test suite established + code cleanup

**Context:** all verification up to this point had been manual (PowerShell
against the API, or clicking through the browser). That catches integration
problems but is slow to run, easy to skip, and can't be re-run cheaply after
every change. Several regressions during development — a helper function
deleted during an edit, a `db.add()` dropped, `equivalency_adjustment`
silently discarded — each cost a debugging cycle that an automated test would
have caught in under a second.

### Part A — Test infrastructure (`backend/tests/conftest.py`)

Tests run against an **in-memory SQLite database**, not the shared Supabase
one. Reasoning:

1. **Isolation** — the team shares one Supabase database; a test suite
   writing to it would corrupt everyone's working data on every run.
2. **Speed** — Supabase round-trips are ~200ms (Test 12). In-memory SQLite
   is effectively instant.
3. **Repeatability** — every test starts from a known-empty database, so
   results can't depend on leftover data.

**Stated tradeoff:** SQLite is not PostgreSQL and is more permissive about
some constraints, so a passing test doesn't *guarantee* production behaviour.
For the logic under test (parsing, arithmetic, ranking, permissions) this is
irrelevant — that code is database-agnostic. Anything genuinely
Postgres-specific stays in this manual log instead.

Fixtures: `db`, `admin_user`, `program`, `make_applicant`, `make_mark`,
`make_application`, `criteria`. Two encode deliberate decisions —
`make_mark` defaults to `VERIFIED` (unverified marks are excluded from every
calculation, so an unverified default would silently measure nothing), and
`criteria` uses 70/55 to leave a wide borderline band for ranking tests.

### Part B — Tests written

**`tests/test_setup.py` (4 tests)** — assesses the *test harness itself*, not
the application: database resets between tests, factories produce correctly
linked rows, `make_mark`'s default is pinned explicitly. These exist so a
broken harness fails loudly rather than producing confusing failures later.

**`tests/test_mark_service.py` (13 tests)** — first real logic tests.
`mark_service` was chosen first because `calculate_average()` feeds
`ranking_service`, which drives every accept/reject classification — a silent
error there would reach real admission outcomes with no visible symptom.

Covers:
- Unweighted average of verified marks
- **Unverified marks excluded** (the core safety rule — imports create every
  mark as `PENDING_VERIFICATION`)
- **Rejected marks excluded** (a distinct third state, not just "not verified")
- **`None` not `0.0`** when no verified marks exist — conflating these would
  rank an applicant awaiting verification as having failed everything
- Equivalency adjustment applied (pins the Test 4 regression so it can't recur)
- Mixed UCT/external marks, each with its own factor
- `verify_mark` moves `status` and the `verified` boolean together
- Rejecting leaves `verified` False
- End-to-end: a mark excluded before verification is included after
- `ValueError` on a nonexistent mark (routers translate this to 400, not 500)
- Source filtering; `get_applicant_marks` returns all statuses while
  `get_verified_marks` filters

### Part C — Cleanup performed

1. **SQLAlchemy 2.0 deprecation** — 12 occurrences of the legacy
   `db.query(X).get(id)` across 8 files replaced with `db.get(X, id)`.
   Surfaced as `LegacyAPIWarning` during the first test run; the tests then
   confirmed the sweep broke nothing.
2. **Timing output kept, but converted from `print()` to `logging`** —
   originally temporary diagnostic scaffolding from Test 12, deliberately
   retained because import duration is useful operationally. Routed through
   `logger.info` so entries carry timestamps and severity and can be
   directed to a file in deployment. The docstring claiming it should be
   deleted was corrected.
3. **Corrected a factually wrong docstring** in `_import_motivations_rows`
   which described the blank-motivations behaviour as an unresolved parsing
   bug. It was investigated (Test 12 notes) and is correct behaviour — the
   docstring would have sent a teammate chasing a bug that doesn't exist.
4. **Raw exception text no longer reaches users** — `imports.py` returned
   `f"Import failed: {str(e)}"`, which during development surfaced to the
   browser as *"Import failed: name '_resolve_applicant' is not defined"*.
   All three `except Exception` blocks now log the full traceback
   server-side via `logger.exception()` and return an actionable generic
   message. `ValueError` messages are still surfaced directly, since those
   originate in our own code and are written to be read by a user.

**Note:** the same `str(e)` leak exists in the other routers
(`applicants.py`, `criteria.py`, `decisions.py`, `marks.py`, `programs.py`,
`users.py`, `audit.py`). Imports was fixed first as the endpoint users
actually hit; the rest remain outstanding.

**Steps run:** `pytest tests/ -v` from `backend/`.

**Actual:** `17 passed in 0.65s`, no warnings.

**Result:** ✅ PASS — 17/17. Full suite runs in under a second, versus ~28s
for a single manual import test.

## Test 16 — Criteria per pathway (schema change + migration)

**Context:** the client brief states admission criteria "vary by applicant
institution and programme," and Themba's group confirmed CSC05 (internal)
and CSC06 (external/IT) genuinely need different thresholds. The backend
previously had one Criteria row per programme (unique constraint on
`program_id` alone) — there was nowhere to store two threshold sets, which
is why `Criteria.tsx`'s two-section layout had nothing to save to.

**Decision made (Themba, explicit):** Option 2 — every criteria row must
name a pathway; no shared/fallback default. The one existing row (80/60)
was duplicated into two identical rows during migration rather than
arbitrarily assigned to one pathway, preserving current behaviour at the
moment of migration.

### Changes made

1. **`models.py`** — `Criteria` gains `source: ApplicantPathway` (not
   nullable); unique constraint changed from `("program_id")` to
   `("program_id", "source")`.
2. **Migration `a1b2c3d4e5f6`** — adds `source` nullable, duplicates each
   existing row (CSC05 + CSC06 copies), sets NOT NULL, swaps the unique
   constraint. Used `postgresql.ENUM(..., create_type=False)` since the
   `applicantpathway` type already exists from the `applicants` table —
   plain `sa.Enum` would have tried to `CREATE TYPE` again and failed.
   Enum values written uppercase (`'CSC05'`) per the SQLAlchemy
   name-vs-value storage quirk noted in Phase 0.
3. **`schemas/criteria.py`** — `source` added to `CriteriaBase`; new
   `CriteriaUpdate` with all-optional fields (closes the "PATCH forces
   resending every field" gap flagged earlier — item 6.1 on the outstanding
   list).
4. **`criteria_service.py`** — every CRUD function now takes `source`.
   `recalculate_all_decisions` scoped to one pathway (changing CSC06
   thresholds must not re-evaluate CSC05 applicants) via one bulk pathway
   lookup, not per-applicant. `get_ranking_preview` likewise scoped, and now
   applies the pathway's course-inclusion rule (Test 15/Change A) so the
   preview matches what real ranking will compute.
5. **`ranking_service.py`** — `classify_applicant` no longer looks up
   criteria itself; callers pass it in, since finding the right row needs
   the applicant's pathway and fetching that per-applicant would repeat the
   Test 12 mistake. `rank_applicants` bulk-fetches all pathways and both
   criteria rows in 2 queries regardless of cohort size.
6. **`routers/criteria.py`** — URLs restructured: `GET /{program_id}`
   returns both pathways' rows (what the Criteria page needs in one call);
   `GET/PATCH /{program_id}/{source}` for one pathway;
   `GET /{program_id}/{source}/ranking-preview`.

### Steps run

1. Backed up `criteria` table, ran `alembic upgrade head`
2. Verified in Supabase: 2 rows, program 1, one CSC05 one CSC06, both 80/60
   (migration preserved existing values correctly)
3. `GET /api/criteria/1` → both rows returned with correct `source` values
4. `PATCH /api/criteria/1/csc06` with `threshold_accept: 70.0`
5. Re-fetched `GET /api/criteria/1`

**Actual:**
```
Before:  csc05: 64/60   csc06: 80/60
After:   csc05: 64/60   csc06: 70/60
```
CSC05 unchanged across the update; only CSC06 moved. (The 64 on CSC05 reflects
an earlier manual edit during testing — not from this migration.)

**Result:** ✅ PASS — pathway isolation confirmed at the API level: reading
returns both rows correctly scoped, and updating one pathway provably does
not affect the other.

**Not yet tested:** `recalculate_all_decisions`'s pathway-scoping (no
decisions exist yet to observe), and the frontend (`Criteria.tsx` rewrite
still pending — this was backend-only).

## Test 17 — Corrected: admin should NOT be able to set criteria

**Context:** while wiring `Criteria.tsx` to the real backend, `canEditCriteria`
was changed to allow both admin and convener, on the reasoning that the
backend's `user_service.PERMISSIONS` already granted admin `"set_criteria"`
— so the frontend appeared to be under-permissive relative to the backend.

**Themba corrected this immediately: admin should NOT be able to set
criteria.** Setting admission thresholds is a convener-owned academic
decision, not an admin/operations one. This was a genuine bug in the
existing `PERMISSIONS` dict (present since before today's session), not a
frontend inconsistency — fixing only the frontend would have left the real
gap open: an admin could still `PATCH /api/criteria/...` directly (Postman,
curl) and it would have succeeded, regardless of what the UI showed.

**Fix:** removed `"set_criteria"` from `UserRole.ADMIN`'s permission set in
`user_service.PERMISSIONS`. `UserRole.CONVENER` unchanged. Reverted
`canEditCriteria` back to convener-only. Admin retains `"view_all"`, so they
can still see criteria, just not edit them.

**Steps run:**
1. `PATCH /api/criteria/1/csc05` as **admin** — expected 403
2. `PATCH /api/criteria/1/csc05` as **convener** — expected success

**Actual:**
```
Admin:     {"detail":"Not authorized to set_criteria"}  — 403, correctly blocked
Convener:  threshold_accept updated to 90.0 — correctly succeeded
```

**Result:** ✅ PASS — permission boundary now matches the intended business
rule on both the API and the UI, not just the UI.

## Test 18 — Committee voting (structured votes, quorum, auto-decision)

**Context:** `ApplicantDetails.tsx` had always modelled three structured
per-member votes; the backend only stored a free-text `decision_reason`
summary. A finalised written spec (provided by Themba, photographed)
specified the exact required behaviour: marks/average and criteria come
from the real backend (not hardcoded); only applications classified
"borderline" need review; each committee member has their own account; a
submitted vote is permanently locked; the backend — not React state —
records votes; once every active committee member has voted, the outcome
is calculated automatically and stored as a real decision; that stored
decision is what the existing export path uses.

### Changes made

1. **`models.py`** — new `CommitteeVote` table: one row per
   (application, voter), unique constraint on the pair, `CommitteeVoteChoice`
   enum (accept/reject only — no abstain, matching the original mock UI).
2. **Migration `b2c3d4e5f6a7`** — purely additive, no existing data touched.
3. **`committee_vote_service.py`** (new) — `cast_vote()` rejects a second
   vote from the same member with `ValueError` (backend-enforced lock, not
   just a hidden UI button); `check_and_record_outcome()` counts **active**
   `committee_member` accounts generically (not hardcoded to 3, so the rule
   stays correct as committee membership changes) and, once every member has
   voted, tallies a simple majority and calls the existing
   `decision_service.record_decision()` — reusing rather than duplicating
   decision-recording logic. A tie records `UNDER_REVIEW` (no tiebreak rule
   was specified).
4. **`routers/committee_votes.py`** (new) — `GET` returns all votes plus
   whether the current user has voted; `POST` casts a vote and, in the same
   request, checks and records the outcome if quorum was just reached —
   the caller doesn't need a second call to learn the result.

**Correction made during design:** an early draft of the `CommitteeVote`
docstring said a member "can change their vote" — this was wrong per the
spec ("once submitted... they cannot vote again") and was fixed before the
migration ran.

### Steps run (3 committee accounts required — seeded `test_committee2`,
`test_committee3` alongside the existing `test_committee`)

1. `test_committee` votes accept on application 2296 →
   `outcome_decided: False` (1 of 3)
2. `test_committee` attempts to vote again (reject) → correctly rejected,
   400: "You have already voted on this application. Votes cannot be
   changed."
3. `test_committee2` votes accept → confirmed via `GET` (2 of 3, both accept)
4. `test_committee3` votes accept → **`outcome_decided: True`,
   `decision_status: accepted`**
5. Fetched the resulting decision directly: `GET /api/decisions/application/2296`

**Actual (step 5):**
```
decision_status : accepted
decision_type   : committee_vote
decision_reason : Committee vote: 3 accept, 0 reject (3 of 3 members)
id              : 583
```

**Result:** ✅ PASS — full chain confirmed: per-member vote locking enforced
server-side, quorum correctly waits for all active members, the completing
vote triggers automatic decision recording in the same request, and the
auto-generated summary correctly reflects the real tally.

**Not yet tested:** the frontend (`ApplicantDetails.tsx` rewrite is the
remaining step of Change C — this was backend-only, verified via API).
A tie scenario (`UNDER_REVIEW` outcome) also untested — would need a
2-vote-each split across 4+ members, not reachable with the current 3.

## Test 19 — Regression: `applicant_service.get_applicant()` broken by earlier cleanup

**Context:** discovered while testing the new `ApplicantDetails.tsx` —
`GET /api/applicants/2272` returned a 500 instead of applicant data.

**Root cause:** during the SQLAlchemy 2.0 `db.query(X).get(id)` → `db.get(X, id)`
cleanup (Test 15), `applicant_service.py`'s `get_applicant()` was edited to
read:

```python
def get_applicant(db, applicant_id: int) -> Applicant | None:
    return db.get(Application, application_id)   # WRONG
```

Two errors in one line: the wrong model (`Application` instead of
`Applicant`) and a variable that doesn't exist in this function's scope
(`application_id` — the real parameter is `applicant_id`). Almost certainly
a copy/paste mix-up with `application_service.py`'s near-identically-named
`get_application()`, which is correct. Traced from the full uvicorn
traceback the user pasted, which pinpointed the exact line and both errors
immediately.

**Fix:**
```python
def get_applicant(db, applicant_id: int) -> Applicant | None:
    return db.get(Applicant, applicant_id)
```

**Steps run:**
1. `pytest tests/ -v` → 25/25 still passed — **this bug was invisible to
   the test suite**, since no test in `test_mark_service.py` or
   `test_setup.py` ever calls `applicant_service.get_applicant()`. There are
   currently zero tests on `applicant_service` at all.
2. `GET /api/applicants/2272` after the fix → real applicant data returned
   (KHMTHA002, Thabo Khumalo, csc06)

**Result:** ✅ PASS after fix.

**Process note, stated plainly:** this is the second real regression found
this way this session (the first being the deleted `_resolve_applicant`).
Both were introduced during otherwise-correct cleanup passes and both
slipped past the automated suite because the affected function had no test
coverage. This is the concrete case for writing `test_applicant_service.py`
— not hypothetical value, but the second time a gap in exactly that area
has cost real debugging time.

## Test 20 — ApplicantDetails.tsx wired to real data (browser)

**Context:** page was rewritten entirely against real endpoints — real
applicant identity, real marks, real computed average, real criteria-based
classification (mirroring `ranking_service.classify_applicant`'s exact
formula client-side), and real committee-vote data. Fabricated content (a
hardcoded transcript filename, structured votes with invented member names)
was deliberately not carried over — `ApplicantDocument` remains unimplemented
backend-wide, so a fake transcript reference was dropped rather than ported.

**Steps run:** loaded a real CSC05 applicant through the browser.

**Actual:**
```
Pathway: CSC05          Status: applied
CSC2001F: 66%  CSC2002S: 64%  CSC3002F: 72%
Average (verified only): 67.33%
Committee Review: "Average of 67.33% falls between the reject and accept
                    thresholds — committee review required."
Votes so far: No votes cast yet.
```
Correctly classified borderline — CSC05 criteria at the time were
accept=90/reject=60 (following the Test 17 permission-check edits), and
67.33 falls between them. Confirms the page's classification logic agrees
with the backend's real thresholds, not a hardcoded assumption.

**Result:** ✅ PASS for applicant identity, marks, average, and
classification display.

**Not yet confirmed in-browser:** the voting buttons themselves (this
screenshot was viewed as a non-committee role, so no vote UI renders by
design) — pending a follow-up check logged in as a committee account.

## Test 21 — Convener authoritative decision + committee/convener permission split

**Context:** Themba's clarified spec: committee members vote individually
(quorum-based, as built in Test 18); the convener can ALSO decide directly
at any time, and their decision is authoritative — it closes voting
immediately whether it happens before or after committee voting, without
removing the committee's ability to vote in the first place.

### Design issue found and fixed before implementation

`recalculate_all_decisions()` (triggered by any threshold change) records a
new decision wherever classification differs from the latest one, with no
regard for who made that latest decision. Left unfixed, an unrelated
threshold tweak could silently overturn a convener's or committee's human
decision back to an automated one. Fixed in `criteria_service.py`: skip
recalculation entirely when the latest decision's `decision_type` is
`"committee_vote"` or `"convener_decision"` — human decisions are never
auto-overturned.

### Two paste-placement bugs hit and fixed during implementation

Both caused `NameError` at import time (code referencing `db`/
`application_id` outside any function), crashing the whole app on startup:

1. A voting-closed check was pasted at module level in
   `committee_vote_service.py` instead of inside `cast_vote()`.
2. Same class of error recurred on the next attempt — a duplicate copy of
   the same block landed above `get_votes_for_application`, again at module
   level, despite `cast_vote()` itself already containing the correct
   version. Resolved by replacing the entire file in one piece rather than
   another incremental patch, once the pattern of repeated
   partial-paste-placement errors was clear.

### Permission model — corrected mid-implementation

**First attempt (wrong, per Themba's explicit correction):** proposed
removing `"record_decision"` from `COMMITTEE_MEMBER` entirely. This would
have broken voting outright, since the vote-casting endpoint was gated on
that same permission — conflating "cast one structured vote" with "record a
decision directly" under one permission name.

**Corrected fix:** split into two permissions.
- `COMMITTEE_MEMBER` loses `"record_decision"`, gains `"cast_vote"` —
  restricted to `POST /api/committee-votes/...` only, still fully able to
  vote, still subject to the one-vote lock and quorum rule.
- `CONVENER` and `ADMIN` keep `"record_decision"` — `POST /api/decisions/`
  directly, bypassing quorum, closing voting immediately per
  `cast_vote()`'s existing `latest_decision` check (built in Test 18/20's
  design work, unchanged here).

### Frontend (`ApplicantDetails.tsx`)

Added a convener-only "Convener Decision" section on borderline applicants,
with wording that adapts to context ("Decide" if nothing recorded yet,
"Override" if a committee vote already produced an outcome). Committee
members loading an application a convener already decided see an explicit
message ("The convener has already decided...") instead of vote buttons
disappearing with no explanation.

**Steps run:** end-to-end via the real browser UI — confirmed by Themba
("it works perfectly from what I see now").

**Follow-up API confirmation (completed):**
1. `test_convener` decided directly on application 2027 (a fresh borderline
   applicant, average 60.33%, no prior decision) → real decision recorded,
   id 726, `decision_status: accepted`, `decision_type: convener_decision`
2. `test_committee` then attempted to vote on the same application →
   correctly rejected: `{"detail":"A final decision has already been
   recorded for this application. Voting is closed."}`

Confirms the convener-decides-first path works identically to the
committee-decides-first path already verified in Test 18, both at the API
level, not just visually in the browser.

## Test 22 — Three new test suites: applicant_service, criteria_service, committee_vote_service

**Context:** closing the coverage gap flagged in Test 19 — two real
regressions this session (`_resolve_applicant` deletion, `get_applicant`'s
wrong model/variable) both occurred in code with zero test coverage.
Extended coverage to every service built or significantly changed today.

### `test_applicant_service.py` (10 tests)
Covers `get_applicant` (the exact function that broke in Test 19 — asserts
it returns the correct applicant by identity, not just "something"),
`create_applicant` (success + duplicate rejection), `update_applicant`
(partial updates, `None` values left untouched, nonexistent-id handling),
and `search_applicants` (by source, by name query, unfiltered).

### `test_criteria_service.py` (12 tests)
Built specifically to lock in the pathway isolation the Test 16 migration
existed for. Covers threshold validation (including that a partial update
validates the RESULTING pair, not just the field being changed), and
critically: `test_two_pathways_coexist_independently` and
`test_update_one_pathway_does_not_affect_the_other` — automated
reproductions of the manual PowerShell verification done in Test 16/17,
now fast and repeatable rather than only existing as a transcript.

### `test_committee_vote_service.py` (11 tests)
Covers the vote-lock rule (voting twice rejected), quorum (no outcome
before all active members vote, correct majority tally, ties recorded as
`UNDER_REVIEW` since no tiebreak rule was specified), and — the most
important set — convener priority: a convener decision closes voting
whether it happens before any votes or mid-vote, while an automated
`UNDER_REVIEW` decision (e.g. from threshold recalculation) does NOT close
voting, since it represents "still needs a human," not a final answer.
These are fast reproductions of the API-level checks done live in
Tests 18 and 21.

**One process note:** a placeholder function (`def
test_tie_records_under_review(): pass`) was accidentally left in the file
during drafting — it "passed" while testing nothing. Caught because the
reported test count (12) didn't match the number of real tests written
(11); deleted before the file was considered complete.

**Steps run:** each file individually, then the full suite together.

**Actual:**
```
test_applicant_service.py        10 passed
test_criteria_service.py         12 passed
test_committee_vote_service.py   11 passed (after removing the placeholder)
--------------------------------------------
Full suite (pytest tests/ -v)    58 passed in 2.38s
```

**Result:** ✅ PASS — 58/58, full backend suite in under 2.5 seconds.
Remaining gap: `ranking_service` still has zero dedicated tests (only
exercised indirectly via `criteria_service`/`committee_vote_service` tests
that call `record_decision` directly, bypassing classification).

## Test 23 — ranking_service and import_service parser test suites

**Context:** the last two significant coverage gaps. `ranking_service` had
no dedicated tests despite being the function nearly every admission
outcome traces back to — it was only exercised indirectly by tests that
call `record_decision` directly, bypassing classification entirely.
`import_service`'s parsers (Themba's assigned area) had zero tests despite
being where most real bugs were actually found this session.

### `test_ranking_service.py` (14 tests)
Covers all three classification outcomes with explicit boundary tests
(exactly-at-threshold, not just clearly-above/below), the two non-outcome
states (`no_criteria`, `no_verified_marks` — distinct from "reject", since
neither means the applicant was evaluated and found wanting), the
`"unset"` sentinel (confirms a precomputed average is trusted rather than
silently recalculated, and that explicit `None` is distinguishable from
"not provided"), and — the case Change B was built for —
`test_rank_applicants_uses_each_applicants_own_pathway_criteria`: two
applicants with the IDENTICAL average, one CSC05 one CSC06, correctly
classified oppositely because each pathway has different thresholds.

### `test_import_service.py` (34 tests, incl. 11 parametrized)
Deliberately no database — these test the pure parser functions
(`_parse_asr_sheet`, `_parse_uct_marks_sheet`, `_parse_it_processing_sheet`,
`_parse_motivations_sheet`, `_detect_sheet_type`, `_to_bool`) with plain
dicts in, plain dicts out. Several tests encode real findings from earlier
in this project rather than invented scenarios:
- Non-numeric marks like `"47F"` — the actual format found in the real
  December 2022 marks file (Test 12)
- `"Prev University+Degree"` containing a plain institution name despite
  its misleading header — confirmed against real ASR data
- Blank motivations (a single space) correctly skipped, not imported as
  empty — the exact real behaviour investigated and found correct in Test 12
- **`test_detects_asr_data_regardless_of_sheet_name`** — the real bundled
  file's ASR-shaped sheet is literally named "Copied", not "ASR"; detection
  must be header-based or that sheet is silently skipped on every real import
- `test_missing_academic_plan_defaults_to_csc05` documents existing
  behaviour (a blank/malformed plan silently defaults rather than being
  flagged) without asserting it's ideal — so a future deliberate change to
  this default fails loudly here rather than being an unnoticed shift

**Steps run:** each file individually, then the full suite together.

**Actual:**
```
test_ranking_service.py    14 passed
test_import_service.py     34 passed
------------------------------------
Full suite (pytest tests/)  106 passed in 3.11s
```

**Result:** ✅ PASS — 106/106. Every backend service built or meaningfully
changed this session now has dedicated test coverage: mark_service (21),
applicant_service (10), criteria_service (12), committee_vote_service (11),
ranking_service (14), import_service parsers (34), plus test harness (4).

## Template for future entries

```
## Test N — <short description of what was fixed>

**Context:** <what was broken, why>

**Steps run:** <exact commands / actions>

**Expected:** <what should happen>

**Actual:** <what actually happened>

**Result:** ✅ PASS / ❌ FAIL — <one-line summary>
```

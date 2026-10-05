# ADMIT — Testing Strategy & Coverage

**Purpose:** explains what this project's automated tests assess, what they
deliberately do not cover, and why. Written so any team member or assessor
can see the reasoning behind the test suite rather than just its contents.

**Status:** infrastructure complete; service-layer tests in progress. This
document is updated as tests are added.

---

## 1. The three testing layers in this project

ADMIT is tested at three levels, each catching a different class of problem.
They are complements, not substitutes — a failure in one would not be caught
by the others.

| Layer | Where | What it catches | Speed |
|---|---|---|---|
| **Frontend unit tests** | `src/pages/*.test.tsx`, Vitest | Component behaviour in isolation — form handling, error states, navigation | Seconds |
| **Backend unit tests** | `backend/tests/`, pytest | Business logic — parsing, ranking, permissions, calculations | Seconds |
| **Manual/integration testing** | `docs/MANUAL_TESTING_LOG.md` | Real files, real database, real network — anything the above simulate away | Minutes |

The manual log is not a lesser form of testing. It covers things automated
tests structurally cannot: real spreadsheet quirks, genuine PostgreSQL
behaviour, network latency, and full browser-to-database flows. The 25-minute
import performance problem (Test 12 in that log) is a concrete example —
no unit test would have detected it.

---

## 2. Test infrastructure (`backend/tests/conftest.py`)

Before any real tests could be written, the suite needed a database to run
against. The decision made here shapes everything else.

### Tests run against in-memory SQLite, not the real Supabase database

**Why:**

1. **Isolation.** The three team members share one Supabase database. A test
   suite that wrote to it would corrupt everyone else's working data every
   time anyone ran it.
2. **Speed.** Measured Supabase round-trip latency is ~200ms
   (see `MANUAL_TESTING_LOG.md` Test 12). A suite doing hundreds of queries
   against it would take minutes; in-memory SQLite is effectively instant.
3. **Repeatability.** Every test starts from a known-empty database, so a
   test cannot pass or fail depending on what data happens to be present.

**The tradeoff, stated honestly:** SQLite is not PostgreSQL. It is more
permissive about certain constraints, so a passing test does not *guarantee*
identical behaviour in production. For the logic under test — parsing,
ranking, permission checks, arithmetic — this gap is irrelevant, since that
code is pure Python and database-agnostic. Anything genuinely
PostgreSQL-specific is verified manually instead and recorded in the manual
testing log.

### Fixtures provided

| Fixture | Provides |
|---|---|
| `db` | A fresh, empty database per test; destroyed afterwards |
| `admin_user` | An active admin account (the role holding every permission) |
| `program` | A programme — almost everything else is scoped by `program_id` |
| `make_applicant` | Factory producing applicants with a chosen pathway |
| `make_mark` | Factory producing marks, defaulting to `VERIFIED` |
| `make_application` | Factory linking an applicant to the test programme |
| `criteria` | Thresholds: accept ≥70, reject ≤55 (55–70 is the borderline band) |

Two of these encode decisions worth knowing:

- **`make_mark` defaults to `VERIFIED`.** Imports create marks as
  `PENDING_VERIFICATION`, and unverified marks are deliberately excluded from
  every average and ranking calculation. A test using an unverified default
  would silently measure nothing at all.
- **`criteria` uses 70/55 deliberately.** This leaves a wide borderline band,
  which is the range most ranking tests need to exercise — an applicant
  scoring in that gap is the case the committee-review workflow exists for.

---

## 3. Current tests

### 3.1 `backend/tests/test_setup.py` — test harness (4 tests)

**These assess the test infrastructure itself, not the application.** They
exist so a failure in the scaffolding is caught immediately, rather than
causing confusing failures in real tests later.

| Test | Asserts | Why it matters |
|---|---|---|
| `test_database_fixture_is_empty` | Each test starts with zero applicants | If state leaked between tests, results would depend on execution order |
| `test_fixtures_create_linked_records` | Factories produce correctly linked applicant → application rows | Foreign keys wired wrongly would make every later test meaningless |
| `test_isolation_between_tests` | Reuses a student number from a previous test without a unique-constraint violation | Directly proves the database is genuinely reset, not just assumed to be |
| `test_mark_fixture_defaults_to_verified` | `make_mark` produces `VERIFIED` marks | Pins the default explicitly, so changing it later fails loudly instead of silently breaking every average test |

**If asked what these cover: they cover the test harness, not the product.**
Their value is that everything built on top can be trusted.

### 3.2 `backend/tests/test_mark_service.py` — mark logic (13 tests)

**Why this service first:** `calculate_average()` feeds `ranking_service`,
which drives every accept/reject classification the system makes. A silent
error here would reach real admission outcomes with no visible symptom,
making it the highest-consequence arithmetic in the codebase.

**Average calculation — the verification rule**

| Test | Asserts |
|---|---|
| `test_average_of_verified_marks` | Baseline unweighted mean |
| `test_unverified_marks_are_excluded` | A mark nobody has verified cannot influence an average, and therefore cannot influence a decision. **The most important assertion in the suite** — imports create every mark as `PENDING_VERIFICATION` |
| `test_rejected_marks_are_also_excluded` | `REJECTED` is a distinct third state, excluded as firmly as unreviewed |
| `test_no_verified_marks_returns_none_not_zero` | "No verified marks" ≠ "scored zero". Returning `0.0` would rank an applicant awaiting verification as having failed everything |
| `test_applicant_with_no_marks_at_all_returns_none` | No mark rows at all must not raise |

**Equivalency adjustment**

| Test | Asserts |
|---|---|
| `test_equivalency_adjustment_is_applied` | An 80 from an institution graded 0.9 counts as 72. **Pins a real regression** — the import pipeline silently discarded this factor for a period (Manual Testing Log, Test 4) |
| `test_mixed_uct_and_external_marks` | UCT and external marks in one average, each with its own factor |

**Verification state transitions**

| Test | Asserts |
|---|---|
| `test_verify_mark_sets_both_status_and_flag` | `status` and the `verified` boolean move together — divergence would make different parts of the system disagree about the same mark |
| `test_rejecting_a_mark_leaves_verified_false` | `verified` means "counts toward rankings", which a rejected mark must not |
| `test_verifying_a_mark_makes_it_count_toward_the_average` | End-to-end: excluded before verification, included after |
| `test_verify_nonexistent_mark_raises_valueerror` | Services raise `ValueError` for bad input, which routers translate to 400. A different exception type would surface as a 500 |

**Read paths**

| Test | Asserts |
|---|---|
| `test_marks_filtered_by_source` | UCT and external marks share one table, separated by `source` |
| `test_get_applicant_marks_returns_all_regardless_of_status` | Distinct from `get_verified_marks` — Applicant Details must show pending marks so a reviewer can act on them |

---

## 4. What tests are for in this project

Tests here are not an attempt to cover every possible input — that is neither
achievable nor the goal. `calculate_average` alone accepts an unbounded range
of float inputs; enumerating them is impossible.

What the suite does instead is pin down **specific behaviours that were
decided deliberately**, so they cannot change silently. Three categories:

### 4.1 Deliberate business rules

Rules the system implements on purpose, where a regression would be a real
correctness failure:

- Unverified marks never influence an average or ranking
- An applicant with no verified marks yields `None`, not `0` — "unranked" and
  "scored zero" are different states
- External marks are adjusted by their institution's equivalency factor
- Permissions are role-based, checked against one central mapping
- A threshold change triggers re-evaluation of every application

### 4.2 Known-tricky edge cases

Cases where the correct behaviour is non-obvious and easy to get wrong:

- Rows missing required fields (skipped and reported, not crashed on)
- Non-numeric marks such as `"47F"` (flagged, not coerced)
- An applicant appearing in both CSC05 and CSC06 (flagged for manual review)
- Empty or absent sheets (handled as a normal case, not an error)

### 4.3 Bugs already encountered

The highest-value category for this project specifically. Several real
regressions occurred during development — a helper function accidentally
deleted, a `db.add()` dropped during an edit, `equivalency_adjustment`
silently discarded on import. Each cost a debugging cycle to rediscover. A
test converts that into an immediate, obvious failure.

---

## 5. What these tests deliberately do NOT cover

Stated explicitly so the suite is not over-trusted:

- **Whether the design is correct.** A test confirms `calculate_average`
  computes an unweighted mean; it cannot tell us the client wanted it
  weighted. (This is a live open question — the brief specifies configurable
  weighting, and `Criteria.weighting_rules` exists but is not yet read by
  any code.)
- **Production database behaviour.** SQLite ≠ PostgreSQL; see §2.
- **Performance.** Nothing in this suite would have caught the 25-minute
  import. Performance is measured manually and logged.
- **Real file quirks.** Actual ASR exports contain surprises no fixture
  reproduces — a sheet named after a course code, a column labelled
  "Prev University+Degree" containing only an institution name, motivation
  columns filled with single spaces. All three were found by testing against
  real files, not fixtures.
- **Full browser-to-database flows.** Covered by the manual testing log.

---

## 6. Running the tests

**Backend** (from `backend/`):

```bash
pytest tests/ -v
```

**Frontend** (from the repository root):

```bash
npm test
```

---

## 7. Test inventory

| Suite | File | Tests | Covers |
|---|---|---|---|
| Backend — infrastructure | `backend/tests/test_setup.py` | 4 | Test harness correctness |
| Backend — mark logic | `backend/tests/test_mark_service.py` | 21 | Average calculation, verification rule, equivalency adjustment, course inclusion, state transitions |
| Backend — applicant CRUD | `backend/tests/test_applicant_service.py` | 10 | `get_applicant` (the function that broke in a real regression), create/update/search |
| Backend — admission criteria | `backend/tests/test_criteria_service.py` | 12 | Per-pathway isolation, threshold validation, true partial updates |
| Backend — committee voting | `backend/tests/test_committee_vote_service.py` | 11 | Vote locking, quorum, majority/tie handling, convener priority |
| Backend — classification | `backend/tests/test_ranking_service.py` | 14 | Accept/reject/borderline boundaries, the `"unset"` sentinel, per-pathway criteria selection |
| Backend — import parsers | `backend/tests/test_import_service.py` | 34 | Sheet parsing, pathway detection, non-numeric marks, sheet-type detection — encodes several real findings from actual ASR files |
| Frontend — login | `src/pages/Login.test.tsx` | 4 | Login for all three roles; error handling on failure |
| **Total** | | **110** | Backend suite (106 tests) runs in ~3.1s |

### Not yet covered (planned)

| Area | Why it matters |
|---|---|
| Permissions | That each role has exactly the access it should — became more important after the admin/criteria and committee/decision permission corrections made this session |
| API/endpoint tests | Status codes, auth gates, at the router level rather than the service level |
| Frontend tests beyond Login | Applicants, Dashboard, ASRImport, ApplicantDetails, Criteria |
| `import_service` database-writing functions | `_import_asr_rows` etc. themselves (as opposed to their parsers) are only verified manually — see Tests 11/12/16 |

*This table is updated as suites are added.*

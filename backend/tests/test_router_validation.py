"""
tests/test_router_validation.py

Router-level tests: request validation and auth gates that only fire at
the FastAPI/Pydantic layer, before a request ever reaches a service
function — a plain service-level test (calling applicant_service.create_applicant
directly, say) can never exercise this, since it skips straight past the
schema Pydantic validates the raw request body against.

See TESTING_STRATEGY.md's own "Not yet covered" list, which named this gap:
"API/endpoint tests: status codes, auth gates, at the router level rather
than the service level." This file is where that coverage lives, growing as
more router-specific cases turn up — it isn't scoped to one endpoint.
"""


def test_create_applicant_missing_required_field_returns_422(client):
    """
    ApplicantCreate requires student_number/first_name/last_name — a request
    missing one should never reach applicant_service.create_applicant() at
    all. FastAPI's own Pydantic validation should reject it with a 422
    before any of our code runs.
    """
    response = client.post("/api/applicants/", json={"last_name": "NoFirstName", "source": "csc05"})
    assert response.status_code == 422
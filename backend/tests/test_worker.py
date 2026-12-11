from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, delete, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from bitelens.accounts.models import User
from bitelens.accounts.service import account_view, ensure_dev_user
from bitelens.equivalences.service import create_equivalence
from bitelens.jobs.models import Job, JobAttempt, ModelCall
from bitelens.jobs.queue import JobError, claim_job, owned_job, renew_lease
from bitelens.meals.models import Verdict
from bitelens.retrieval.models import EquivalenceEmbedding
from bitelens.settings import Settings
from bitelens.verdict.judge import AttemptError, FakeJudge, JudgeFacts, JudgeResult
from bitelens.worker.service import Worker, configured_judge
from tests.meal_api import confirm, create_draft, install_plan, signed, two_slot_plan
from tests.meal_api import create_equivalence as add_food
from tests.setup_api import API

pytestmark = pytest.mark.db


@pytest.fixture
def sessions(db_connection: Connection) -> sessionmaker[Session]:
    return sessionmaker(db_connection, join_transaction_mode="create_savepoint")


@pytest.fixture
def meal(db_client: TestClient, db_session: Session) -> tuple[str, dict[str, str]]:
    owner = signed(db_client, "worker-test")
    install_plan(db_session, owner.account, two_slot_plan())
    items = [{"kind": "blocks", "blocks": {"PROT": "1", "CHO": "1"}}]
    draft = create_draft(db_client, owner.headers, items)
    response = confirm(db_client, owner.headers, draft["id"], "initial")
    assert response.status_code == 200, response.text
    assert response.json()["revisions"][0]["verdict"]["state"] == "computing"
    return f"{API}/meals/{response.json()['id']}", owner.headers


class HookJudge(FakeJudge):
    def __init__(self, hook: Callable[[], None]) -> None:
        self.hook = hook

    def judge(self, facts: JudgeFacts, timeout: float) -> JudgeResult:
        self.hook()
        return super().judge(facts, timeout)


def test_confirmation_worker_and_api_preserve_facts(
    db_client: TestClient,
    meal: tuple[str, dict[str, str]],
    sessions: sessionmaker[Session],
) -> None:
    path, _ = meal
    before = db_client.get(path).json()["revisions"][0]
    worker = Worker(sessions, configured_judge(Settings(environment="test")))
    assert worker.run_once()
    assert not worker.run_once()

    after = db_client.get(path).json()["revisions"][0]
    assert after["comparison"] == before["comparison"]
    assert after["verdict"]["state"] == "on_plan"
    assert "PROT" in after["verdict"]["explanation"]
    assert after["verdict"]["prompt_version"] == "judge-v1"
    with sessions.begin() as db:
        verdict = db.scalars(select(Verdict)).one()
        call = db.scalars(select(ModelCall)).one()
        assert verdict.model_call_id == call.id
        assert (call.provider, call.outcome, call.input_tokens, call.cost_usd) == (
            "fake",
            "succeeded",
            0,
            Decimal(0),
        )
        assert call.latency_ms is not None
        assert verdict.input_snapshot is not None
        assert "actor_id" not in verdict.input_snapshot
        assert str(verdict.user_id) not in str(verdict.input_snapshot)


@pytest.mark.parametrize(
    "error", [JobError.REFUSED, JobError.INVALID_OUTPUT, JobError.AUTHORIZATION]
)
def test_permanent_failure_is_not_retried_and_can_be_requested_again(
    db_client: TestClient,
    meal: tuple[str, dict[str, str]],
    sessions: sessionmaker[Session],
    error: JobError,
) -> None:
    def refuse() -> None:
        raise AttemptError(error)

    path, headers = meal
    worker = Worker(sessions, HookJudge(refuse))
    assert worker.run_once()
    assert not worker.run_once()
    with sessions.begin() as db:
        assert db.scalars(select(Job)).one().attempt_count == 1
        assert db.scalars(select(ModelCall)).one().outcome == error
    failed = db_client.get(path).json()["revisions"][0]["verdict"]
    assert (failed["state"], failed["error_class"]) == ("failed", error)

    for _ in range(2):
        response = db_client.post(f"{path}/verdict/retry", headers=headers)
        assert response.status_code == 202, response.text
    assert Worker(sessions, FakeJudge()).run_once()
    assert db_client.get(path).json()["revisions"][0]["verdict"]["state"] == "on_plan"
    with sessions.begin() as db:
        assert db.scalar(select(func.count()).select_from(Job)) == 2


def test_retry_after_and_three_attempt_limit(
    meal: tuple[str, dict[str, str]],
    sessions: sessionmaker[Session],
) -> None:
    def rate_limited() -> None:
        raise AttemptError(JobError.RATE_LIMIT, retry_after=45)

    worker = Worker(sessions, HookJudge(rate_limited))
    for attempt in range(1, 4):
        start = datetime.now(UTC)
        assert worker.run_once()
        assert not worker.run_once()
        with sessions.begin() as db:
            job = db.scalars(select(Job)).one()
            assert job.attempt_count == attempt
            if attempt < 3:
                assert job.state == "queued"
                assert job.run_after >= start + timedelta(seconds=45)
                job.run_after = start
            else:
                assert (job.state, job.error_class) == ("failed", JobError.RATE_LIMIT)
            outcomes = db.scalars(select(JobAttempt.outcome).order_by(JobAttempt.number)).all()
            assert outcomes == (["retry"] * min(attempt, 2) + ["failed"] * (attempt == 3))


def test_expired_queued_job_fails_without_a_provider_attempt(
    meal: tuple[str, dict[str, str]],
    sessions: sessionmaker[Session],
) -> None:
    with sessions.begin() as db:
        db.execute(update(Job).values(deadline=datetime.now(UTC) - timedelta(seconds=1)))
    assert Worker(sessions, FakeJudge()).run_once()
    with sessions.begin() as db:
        job = db.scalars(select(Job)).one()
        assert (job.state, job.attempt_count, job.error_class) == ("failed", 0, JobError.DEADLINE)
        assert db.scalar(select(func.count()).select_from(ModelCall)) == 0


def test_edit_during_provider_call_keeps_stale_result_in_history(
    db_client: TestClient,
    meal: tuple[str, dict[str, str]],
    sessions: sessionmaker[Session],
) -> None:
    path, headers = meal

    def edit() -> None:
        response = db_client.post(
            f"{path}/edits",
            headers=headers,
            json={
                "base_revision": 1,
                "items": [
                    {"kind": "blocks", "blocks": {"PROT": "0", "CHO": "1"}},
                ],
            },
        )
        assert response.status_code == 201, response.text
        assert confirm(db_client, headers, response.json()["id"], "edit").status_code == 200

    assert Worker(sessions, HookJudge(edit)).run_once()
    assert Worker(sessions, FakeJudge()).run_once()
    history = db_client.get(path).json()["revisions"]
    assert [revision["verdict"]["state"] for revision in history] == ["stale", "off_plan"]
    with sessions.begin() as db:
        assert set(db.scalars(select(Job.state))) == {"stale", "succeeded"}
        assert db.scalar(select(Verdict.result_label).where(Verdict.state == "stale")) == "on_plan"


def test_deleting_meal_during_call_cancels_job_and_discards_response(
    db_client: TestClient,
    meal: tuple[str, dict[str, str]],
    sessions: sessionmaker[Session],
) -> None:
    path, headers = meal

    def delete_meal() -> None:
        assert db_client.delete(path, headers=headers).status_code == 204

    assert Worker(sessions, HookJudge(delete_meal)).run_once()
    with sessions.begin() as db:
        assert db.scalars(select(Job.state)).one() == "cancelled"
        assert db.scalars(select(JobAttempt.outcome)).one() == "cancelled"
        assert db.scalars(select(ModelCall.outcome)).one() == "cancelled"
        verdict = db.scalars(select(Verdict)).one()
        assert verdict.state == "stale"
        assert verdict.explanation is None


def test_hybrid_search_falls_back_then_finds_a_vector_only_match(
    db_client: TestClient,
    sessions: sessionmaker[Session],
) -> None:
    owner = signed(db_client, "retrieval-test")
    entry = add_food(db_client, owner.headers, "Palta", {"FAT": "1"}, preparation="cruda")
    endpoint = f"{API}/equivalences/search"
    assert (
        db_client.get(endpoint, params={"q": "palta"}).json()[0]["current_version_id"]
        == entry["id"]
    )
    assert db_client.get(endpoint, params={"q": "aguacate"}).json() == []
    assert Worker(sessions, FakeJudge()).run_once()
    assert (
        db_client.get(endpoint, params={"q": "aguacate"}).json()[0]["current_version_id"]
        == (entry["id"])
    )
    assert db_client.get(endpoint, params={"q": "aguacate", "block": "CHO"}).json() == []
    other = signed(db_client, "retrieval-other")
    assert other.account.id != owner.account.id
    assert db_client.get(endpoint, params={"q": "aguacate"}).json() == []
    with sessions.begin() as db:
        assert db.scalar(select(func.count()).select_from(EquivalenceEmbedding)) == 1


def test_skip_locked_renewal_and_expiry_fence(migrated_engine: Engine) -> None:
    from bitelens.equivalences.schemas import EquivalenceInput

    sessions = sessionmaker(migrated_engine)
    with sessions.begin() as db:
        account = account_view(ensure_dev_user(db, f"worker-{uuid4().hex[:16]}"))
    try:
        with sessions() as db:
            create_equivalence(
                db,
                account,
                EquivalenceInput.model_validate(
                    {
                        "name": "Palta",
                        "preparation": "cruda",
                        "blocks": {"FAT": "1"},
                        "reference_quantity": {"amount": "100", "unit": "g"},
                        "scaling": "linear",
                        "composite_method": "not_compound",
                        "source": "user_defined",
                    }
                ),
            )

        now = datetime.now(UTC)
        with sessions.begin() as db:
            first = claim_job(db, now)
            assert first is not None
            claimed = db.get(Job, first.id)
            assert claimed is not None
            assert claimed.lease_until == now + timedelta(seconds=120)
            with sessions.begin() as other:
                assert claim_job(other, now) is None

        with sessions.begin() as db:
            assert renew_lease(db, first)
            claimed = db.get(Job, first.id)
            assert claimed is not None
            assert claimed.lease_until is not None
            assert claimed.lease_until > now + timedelta(seconds=120)
            claimed.lease_until = now - timedelta(seconds=1)

        with sessions.begin() as db:
            second = claim_job(db, datetime.now(UTC))
            assert second is not None
            assert second.attempt == 2
            assert second.id == first.id
            assert second.token != first.token
            assert owned_job(db, first) is None
            assert owned_job(db, second) is not None
            assert db.scalar(select(JobAttempt.error_class).where(JobAttempt.number == 1)) == (
                JobError.LEASE_EXPIRED
            )
    finally:
        with sessions.begin() as db:
            db.execute(delete(User).where(User.id == account.id))

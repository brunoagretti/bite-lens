"""Claim, load immutable inputs, execute outside a transaction, and publish under the lease."""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from threading import Event, Thread
from time import monotonic
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from bitelens.equivalences.models import Equivalence, EquivalenceVersion
from bitelens.jobs.models import Job, ModelCall
from bitelens.jobs.queue import (
    Claim,
    JobError,
    claim_job,
    end_job,
    owned_job,
    renew_lease,
    retry_or_fail,
)
from bitelens.meals.models import MealRevision, Verdict
from bitelens.retrieval.embeddings import Embedder, FakeEmbedder
from bitelens.retrieval.models import EquivalenceEmbedding
from bitelens.settings import Settings
from bitelens.verdict.anthropic import AnthropicJudge
from bitelens.verdict.facts import judge_facts, lock_verdict_target
from bitelens.verdict.judge import (
    AttemptError,
    FakeJudge,
    Judge,
    JudgeFacts,
    JudgeResult,
    Usage,
    validate_result,
)
from bitelens.worker.budget import check_budget

logger = logging.getLogger(__name__)
HEARTBEAT_SECONDS = 30
PROVIDER_TIMEOUT = 60.0


def configured_judge(settings: Settings) -> Judge | None:
    if settings.environment == "test":
        return FakeJudge()
    if settings.judge_provider == "fake" or (
        settings.judge_provider is None and settings.dev_sign_in
    ):
        return FakeJudge()
    if (
        settings.judge_provider == "anthropic"
        and settings.anthropic_api_key is not None
        and (key := settings.anthropic_api_key.get_secret_value())
        and (model := settings.anthropic_model_id)
        and (input_rate := settings.anthropic_input_usd_per_million)
        and (output_rate := settings.anthropic_output_usd_per_million)
    ):
        return AnthropicJudge(key, model, input_usd=input_rate, output_usd=output_rate)
    return None


@dataclass(frozen=True, slots=True)
class Target:
    state: str
    verdict: Verdict | None = None
    revision: MealRevision | None = None
    version: EquivalenceVersion | None = None


def lock_target(db: Session, claim: Claim) -> Target:
    # Meal deletion and verdict publication take the same locks in meal, then job order.
    if claim.revision_id is not None:
        row = lock_verdict_target(db, claim.user_id, claim.revision_id)
        if row is None:
            return Target("cancelled")
        meal, revision, verdict = row
        if meal.status == "deleted":
            return Target("cancelled", verdict)
        if meal.current_revision != revision.revision:
            return Target("stale", verdict)
        if meal.status != "confirmed" or verdict.state != "computing" or verdict.reasons:
            return Target("cancelled")
        return Target("ready", verdict, revision)

    equivalence_row = db.execute(
        select(Equivalence, EquivalenceVersion)
        .join(
            EquivalenceVersion,
            and_(
                EquivalenceVersion.user_id == Equivalence.user_id,
                EquivalenceVersion.equivalence_id == Equivalence.id,
            ),
        )
        .where(Equivalence.user_id == claim.user_id, EquivalenceVersion.id == claim.version_id)
        .with_for_update(of=Equivalence)
    ).one_or_none()
    if equivalence_row is None or equivalence_row[0].archived_at is not None:
        return Target("cancelled")
    eq, version = equivalence_row
    latest = db.scalar(
        select(func.max(EquivalenceVersion.revision)).where(
            EquivalenceVersion.user_id == claim.user_id,
            EquivalenceVersion.equivalence_id == eq.id,
        )
    )
    return Target("ready", version=version) if latest == version.revision else Target("stale")


@dataclass(frozen=True, slots=True)
class JudgeWork:
    judge: Judge
    facts: JudgeFacts
    call_id: UUID


@dataclass(frozen=True, slots=True)
class EmbedWork:
    text: str
    call_id: UUID


type Work = JudgeWork | EmbedWork
type Result = JudgeResult | list[float]


def close_obsolete(db: Session, job: Job, target: Target, now: datetime) -> None:
    end_job(db, job, now, target.state)
    if target.verdict is not None and target.verdict.state == "computing":
        target.verdict.state = "stale"


class Worker:
    def __init__(
        self,
        sessions: Callable[[], Session],
        judge: Judge | None,
        embedder: Embedder | None = None,
    ) -> None:
        self.sessions = sessions
        self.judge = judge
        self.embedder = embedder if embedder is not None else FakeEmbedder()

    def run_once(self) -> bool:
        with self.sessions() as db, db.begin():
            claim = claim_job(db, datetime.now(UTC))
        if claim is None:
            return False
        work = self._prepare(claim)
        if work is None:
            return True

        started = monotonic()
        result: Result | None = None
        error: AttemptError | None = None
        usage = Usage()
        with self._heartbeat(claim):
            try:
                timeout = min(
                    PROVIDER_TIMEOUT, (claim.deadline - datetime.now(UTC)).total_seconds()
                )
                if timeout <= 0:
                    raise AttemptError(JobError.DEADLINE)
                if isinstance(work, JudgeWork):
                    judged = work.judge.judge(work.facts, timeout)
                    validate_result(work.facts, work.judge, judged)
                    result, usage = judged, judged.usage
                else:
                    result = self.embedder.embed(work.text)
                    usage = Usage(0, 0, Decimal(0))
            except AttemptError as exc:
                error, usage = exc, exc.usage
            except Exception as exc:
                logger.error("Adapter failed (%s)", type(exc).__name__)
                error = AttemptError(JobError.INTERNAL)
        self._finish(claim, work, result, error, usage, round((monotonic() - started) * 1000))
        return True

    @contextmanager
    def _heartbeat(self, claim: Claim) -> Iterator[None]:
        stop = Event()

        def renew() -> None:
            while not stop.wait(HEARTBEAT_SECONDS):
                try:
                    with self.sessions() as db, db.begin():
                        if not renew_lease(db, claim):
                            return
                except SQLAlchemyError as exc:
                    logger.error("Lease renewal failed (%s)", type(exc).__name__)

        thread = Thread(target=renew, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()

    def _prepare(self, claim: Claim) -> Work | None:
        with self.sessions() as db, db.begin():
            target = lock_target(db, claim)
            job = owned_job(db, claim)
            if job is None:
                return None
            now = datetime.now(UTC)
            if target.state != "ready":
                close_obsolete(db, job, target, now)
                return None
            if (error := claim.terminal_error) is not None or now >= claim.deadline:
                self._fail(db, job, target.verdict, now, AttemptError(error or JobError.DEADLINE))
                return None
            if target.version is not None:
                version = target.version
                call = self._call(db, job, now, "fake", self.embedder.model_id)
                return EmbedWork(f"{version.name} {version.preparation}", call.id)
            if target.revision is None or self.judge is None:
                self._fail(db, job, target.verdict, now, AttemptError(JobError.DISABLED))
                return None

            facts = judge_facts(db, target.revision)
            try:
                estimate = Decimal(0)
                if isinstance(self.judge, AnthropicJudge):
                    estimate = self.judge.reserve(facts)
                    check_budget(db, job, now, estimate)
            except AttemptError as exc:
                self._fail(db, job, target.verdict, now, exc)
                return None
            call = self._call(
                db,
                job,
                now,
                self.judge.provider,
                self.judge.model_id,
                self.judge.prompt_version,
                estimate,
            )
            return JudgeWork(self.judge, facts, call.id)

    @staticmethod
    def _call(
        db: Session,
        job: Job,
        now: datetime,
        provider: str,
        model_id: str,
        prompt_version: str | None = None,
        reservation: Decimal = Decimal(0),
    ) -> ModelCall:
        call = ModelCall(
            user_id=job.user_id,
            job_id=job.id,
            attempt_number=job.attempt_count,
            started_at=now,
            provider=provider,
            model_id=model_id,
            prompt_version=prompt_version,
            outcome="running",
            reserved_usd=reservation,
        )
        db.add(call)
        db.flush()
        return call

    @staticmethod
    def _fail(
        db: Session,
        job: Job,
        verdict: Verdict | None,
        now: datetime,
        error: AttemptError,
    ) -> None:
        retry_or_fail(db, job, now, error.code, error.retry_after)
        if verdict is not None and job.state == "failed":
            verdict.state = "failed"
            verdict.error_class = error.code

    def _finish(
        self,
        claim: Claim,
        work: Work,
        result: Result | None,
        error: AttemptError | None,
        usage: Usage,
        latency_ms: int,
    ) -> None:
        with self.sessions() as db, db.begin():
            target = lock_target(db, claim)
            job = owned_job(db, claim)
            call = db.get(ModelCall, work.call_id, with_for_update=True)
            if call is not None:
                call.input_tokens, call.output_tokens = usage.input_tokens, usage.output_tokens
                call.cost_usd, call.latency_ms = usage.cost_usd, latency_ms
            if job is None:
                return
            now = datetime.now(UTC)
            verdict = target.verdict
            if isinstance(work, JudgeWork) and verdict is not None and verdict.state == "computing":
                verdict.model_call_id = work.call_id
                verdict.model_id = work.judge.model_id
                verdict.prompt_version = work.judge.prompt_version
                verdict.input_snapshot = work.facts.model_dump(mode="json")
            if target.state != "ready":
                if (
                    target.state == "stale"
                    and isinstance(result, JudgeResult)
                    and verdict is not None
                ):
                    verdict.explanation = result.output.explanation
                    verdict.result_label = result.output.verdict
                close_obsolete(db, job, target, now)
                return
            if now >= claim.deadline:
                error = AttemptError(JobError.DEADLINE)
            if error is not None:
                if call is not None:
                    call.outcome = error.code
                self._fail(db, job, verdict, now, error)
                return
            if isinstance(result, JudgeResult) and verdict is not None:
                verdict.state = verdict.result_label = result.output.verdict
                verdict.explanation = result.output.explanation
                verdict.rules_version = result.rules_version
            elif isinstance(result, list) and target.version is not None:
                db.execute(
                    insert(EquivalenceEmbedding)
                    .values(
                        user_id=claim.user_id,
                        version_id=target.version.id,
                        model_id=self.embedder.model_id,
                        embedding=result,
                    )
                    .on_conflict_do_nothing()
                )
            else:
                self._fail(db, job, verdict, now, AttemptError(JobError.INTERNAL))
                return
            end_job(db, job, now, "succeeded")

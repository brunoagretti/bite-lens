"""Run both synthetic reports against the current worker and retrieval path."""

import json
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session, sessionmaker

from bitelens.accounts.service import account_view, ensure_dev_user
from bitelens.engine.blocks import Block, normalize_vector
from bitelens.engine.difference import Target, compare
from bitelens.equivalences.schemas import EquivalenceInput
from bitelens.equivalences.service import create_equivalence, search_equivalences
from bitelens.meals.views import result_view
from bitelens.settings import get_settings
from bitelens.verdict.baseline import baseline_score
from bitelens.verdict.judge import BlockFact, FakeJudge, JudgeFacts, validate_result
from bitelens.verdict.pending import MealMode, pending_reasons
from bitelens.worker.service import Worker

EVALS = Path(__file__).resolve().parent
ROOT = EVALS.parent


def retrieval_report(sessions: sessionmaker[Session]) -> dict[str, object]:
    dataset = json.loads((EVALS / "retrieval-cases.json").read_text("utf-8"))
    with sessions.begin() as db:
        account = account_view(ensure_dev_user(db, "synthetic-retrieval"))
    entries = {}
    with sessions() as db:
        for entry in dataset["equivalences"]:
            created = create_equivalence(
                db,
                account,
                EquivalenceInput.model_validate(
                    {
                        "name": entry["name"],
                        "preparation": entry["preparation"],
                        "reference_quantity": {"amount": "100", "unit": "g"},
                        "blocks": {entry["block"]: "1"},
                        "scaling": "linear",
                        "composite_method": "direct_equivalence"
                        if entry.get("composite")
                        else "not_compound",
                        "source": "user_defined",
                    }
                ),
            )
            entries[entry["id"]] = created.id
    worker = Worker(sessions, FakeJudge())
    while worker.run_once():
        pass

    report: dict[str, object] = {"set": dataset["version"], "embedder": worker.embedder.model_id}
    with sessions() as db:
        for name in ("lexical", "hybrid"):
            ranks = []
            abstained = no_match = 0
            for query in dataset["queries"]:
                block = Block(query["block"]) if "block" in query else None
                ranked = [
                    row.id
                    for row in search_equivalences(
                        db,
                        account,
                        query["text"],
                        block,
                        hybrid=name == "hybrid",
                    )
                ]
                if query["gold"] is None:
                    no_match += 1
                    abstained += not ranked
                    continue
                gold = entries[query["gold"]]
                ranks.append(ranked.index(gold) + 1 if gold in ranked else 0)
            report[name] = {
                "n": len(ranks),
                **{
                    f"recall@{k}": round(sum(0 < r <= k for r in ranks) / len(ranks), 3)
                    for k in (1, 3, 5)
                },
                "mrr": round(sum(1 / r for r in ranks if r) / len(ranks), 3),
                "abstained": abstained,
                "no_match_cases": no_match,
            }
    return report


def judge_report() -> dict[str, object]:
    dataset = json.loads(
        (ROOT / "contracts/examples/adherence-cases.json").read_text("utf-8"),
        parse_float=Decimal,
    )
    fake = FakeJudge()
    counts: dict[str, dict[str, int]] = {}
    evaluated = agreement = gated = 0
    for case in dataset["cases"]:
        targets = {
            Block(key): Target(value["min"], value["max"], value["weight"]) if value else None
            for key, value in case["targets"].items()
        }
        results = compare(targets, normalize_vector(case["observed"]))
        if pending_reasons(
            results,
            mode=MealMode(case["mode"]),
            confirmed=case["confirmed"],
            open_blocking_questions=len(case["open_blocking_questions"]),
        ):
            gated += 1
            continue
        score = baseline_score(results)
        if score is None:
            raise ValueError(f"Missing baseline for {case['id']}")
        # Fixed cut points for comparing this synthetic fixture.
        expected = "on_plan" if score == 100 else "minor_deviation" if score >= 75 else "off_plan"
        facts = JudgeFacts(
            blocks=[
                BlockFact(**result_view(result).model_dump(), evidence=["synthetic"])
                for result in results
            ],
            slot="synthetic",
            required=True,
            variant="rest",
            plan_version=UUID(int=0),
            items=[],
            questions=[],
            rules_version=dataset["rules_version"],
        )
        judged = fake.judge(facts, 60)
        validate_result(facts, fake, judged)
        label = judged.output.verdict
        row = counts.setdefault(expected, {})
        row[label] = row.get(label, 0) + 1
        evaluated += 1
        agreement += label == expected
    return {
        "set": "adherence-cases.json",
        "model": fake.model_id,
        "evaluated": evaluated,
        "gated": gated,
        "agreements": agreement,
        "agreement": round(agreement / evaluated, 3),
        "counts_by_baseline_then_fake": counts,
    }


def main() -> None:
    url = make_url(get_settings().database_url)
    name = f"bitelens_eval_{uuid4().hex[:12]}"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as db:
        db.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(url.set(database=name))
    try:
        config = Config(ROOT / "backend/alembic.ini")
        rendered = engine.url.render_as_string(hide_password=False).replace("%", "%%")
        config.set_main_option("sqlalchemy.url", rendered)
        config.attributes["configure_logger"] = False
        command.upgrade(config, "head")
        print(
            json.dumps(
                {
                    "retrieval": retrieval_report(sessionmaker(engine)),
                    "judge": judge_report(),
                },
                indent=2,
                sort_keys=True,
            )
        )
    finally:
        engine.dispose()
        with admin.connect() as db:
            db.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


if __name__ == "__main__":
    main()

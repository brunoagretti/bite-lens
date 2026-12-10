"""Check the specification's references, examples and arithmetic, not an app."""

import json
import math
import re
from copy import deepcopy
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
BLOCKS = {"PT", "CHO", "VEG_A", "VEG_B", "GRASA", "FRUTA"}


def read_json(path):
    def reject_constant(value):
        raise ValueError(f"Non-finite JSON number: {value}")

    return json.loads(path.read_text(), parse_constant=reject_constant)


API = read_json(ROOT / "contracts/openapi.json")


def resolve(reference):
    assert reference.startswith("#/"), reference
    value = API
    for part in reference[2:].split("/"):
        value = value[part.replace("~1", "/").replace("~0", "~")]
    return value


def walk(value):
    if isinstance(value, dict):
        if "$ref" in value:
            resolve(value["$ref"])
        for child in value.values():
            walk(child)
    elif isinstance(value, list):
        for child in value:
            walk(child)


def check_schema_subset(value, schema, location="root"):
    if "$ref" in schema:
        return check_schema_subset(value, resolve(schema["$ref"]), location)
    if "anyOf" in schema:
        for option in schema["anyOf"]:
            try:
                check_schema_subset(value, option, location)
                return
            except (AssertionError, ValueError, TypeError):
                pass
        raise AssertionError(f"{location}: no anyOf alternative matched")
    if "enum" in schema:
        assert value in schema["enum"], f"{location}: enum"
    if "const" in schema:
        assert value == schema["const"], f"{location}: const"
    types = schema.get("type", [])
    if isinstance(types, str):
        types = [types]
    checks = {
        "null": value is None,
        "boolean": isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "string": isinstance(value, str),
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
    }
    assert not types or any(checks[t] for t in types), f"{location}: type {types}"
    if value is None:
        return
    if isinstance(value, dict):
        assert set(schema.get("required", [])).issubset(value), f"{location}: required"
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        if extra is False:
            assert not set(value).difference(props), f"{location}: extra fields"
        for key, child in value.items():
            child_schema = props.get(key, extra if isinstance(extra, dict) else {})
            check_schema_subset(child, child_schema, f"{location}.{key}")
    elif isinstance(value, list):
        assert len(value) >= schema.get("minItems", 0), f"{location}: minItems"
        assert len(value) <= schema.get("maxItems", math.inf), f"{location}: maxItems"
        if schema.get("uniqueItems"):
            assert len({json.dumps(x, sort_keys=True) for x in value}) == len(value)
        for index, item in enumerate(value):
            check_schema_subset(item, schema.get("items", {}), f"{location}[{index}]")
    elif isinstance(value, str):
        assert len(value) >= schema.get("minLength", 0), f"{location}: minLength"
        if "pattern" in schema:
            assert re.search(schema["pattern"], value), f"{location}: pattern"
        if schema.get("format") == "uuid":
            UUID(value)
        elif schema.get("format") == "date":
            date.fromisoformat(value)
        elif schema.get("format") == "date-time":
            assert datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        assert math.isfinite(value), f"{location}: non-finite"
        assert value >= schema.get("minimum", -math.inf), f"{location}: minimum"
        assert value <= schema.get("maximum", math.inf), f"{location}: maximum"
        assert value > schema.get("exclusiveMinimum", -math.inf)


def check_targets(targets):
    assert set(targets) == BLOCKS
    for target in targets.values():
        if target is not None:
            assert target["minimum"] <= target["maximum"]


def check_sync_confirmation_fixtures(batch):
    """Validate confirm_meal payloads and their duplicated transport metadata."""
    check_schema_subset(batch, resolve("#/components/schemas/SyncPushInput"))
    for operation in batch["operations"]:
        if operation["operation_type"] != "confirm_meal":
            continue
        payload = operation["payload"]
        check_schema_subset(payload, resolve("#/components/schemas/MealConfirmInput"))
        assert operation["snapshot"] == payload["snapshot"], "sync: snapshot mismatch"
        assert operation["base_revision"] == payload["base_revision"], "sync: base_revision mismatch"


def check_manual_question_fixture(question):
    """Check only manual_blocks resolution invariants used by these fixtures."""
    check_schema_subset(question, resolve("#/components/schemas/Question"))
    resolution = question["resolution"]
    if resolution is None or resolution["kind"] != "manual_blocks":
        return
    assert set(question["affected_blocks"]).issubset(resolution["covered_blocks"]), "question: uncovered affected blocks"
    assert resolution["meal_revision"] > 0, "question: manual resolution requires a positive revision"


def reference_arithmetic(case):
    """Sanity-check the documented formula on synthetic golden examples."""
    selected = {k: v for k, v in case["targets"].items() if v is not None}
    if not selected or not case["confirmed"] or case["unresolved_questions"]:
        return None
    if any(case["observed"][k] is None for k in selected):
        return None
    components, total_weight = Decimal(0), Decimal(0)
    for block, target in selected.items():
        lower, upper, actual = map(
            lambda x: Decimal(str(x)),
            (target["minimum"], target["maximum"], case["observed"][block]),
        )
        distance = max(lower - actual, Decimal(0), actual - upper)
        component = max(Decimal(0), 1 - distance / max(upper, Decimal(1)))
        weight = Decimal(str(target.get("weight", 1)))
        components += component * weight
        total_weight += weight
    return int((100 * components / total_weight).quantize(Decimal(1), rounding=ROUND_HALF_UP))


walk(API)
assert API["openapi"] == "3.1.0"
ids = set()
operations = 0
for path, item in API["paths"].items():
    for method, operation in item.items():
        operation_id = operation["operationId"]
        assert operation_id not in ids
        ids.add(operation_id)
        operations += 1
        names = {p["name"] for p in operation.get("parameters", []) if p["in"] == "path"}
        assert names == set(re.findall(r"\{([^}]+)\}", path)), path
        assert operation["responses"]

examples = {
    "plan-sintetico.json": "PlanVersionInput",
    "confirmacion-manual.json": "MealConfirmInput",
    "pregunta-aceite.json": "Question",
    "pregunta-resuelta-manual.json": "Question",
    "sync-lote.json": "SyncPushInput",
}
fixtures = {}
for filename, schema_name in examples.items():
    fixtures[filename] = read_json(ROOT / "contracts/examples" / filename)
    check_schema_subset(fixtures[filename], resolve(f"#/components/schemas/{schema_name}"), filename)
    if schema_name == "Question":
        check_manual_question_fixture(fixtures[filename])
check_sync_confirmation_fixtures(fixtures["sync-lote.json"])

plan = fixtures["plan-sintetico.json"]
ZoneInfo(plan["timezone"])
slots = {slot["id"] for slot in plan["meal_slots"]}
assert len(slots) == len(plan["meal_slots"])
for variant in plan["variants"].values():
    assert set(variant["targets_by_slot"]) == slots
    for targets in variant["targets_by_slot"].values():
        check_targets(targets)

golden = read_json(ROOT / "contracts/examples/adherencia-casos.json")
assert len({case["id"] for case in golden["cases"]}) == len(golden["cases"])
for case in golden["cases"]:
    check_schema_subset(case["targets"], resolve("#/components/schemas/Targets"))
    check_schema_subset(case["observed"], resolve("#/components/schemas/BlockVector"))
    check_targets(case["targets"])
    assert reference_arithmetic(case) == case["expected_score"], case["id"]

# Integrate existing fixtures without treating an unknown oil answer as "no".
pending = fixtures["pregunta-aceite.json"]
resolved = fixtures["pregunta-resuelta-manual.json"]
confirmation = fixtures["confirmacion-manual.json"]
for field in ("id", "code", "affected_blocks", "answer_state", "answer_text"):
    assert pending[field] == resolved[field], f"manual resolution changed {field}"
assert pending["answer_state"] == "unknown" and pending["resolution"] is None
assert pending["blocking"] and resolved["blocking"]
integrated_confirmation = deepcopy(confirmation)
integrated_confirmation["resolved_questions"] = [{
    "question_id": resolved["id"],
    "answer_state": resolved["answer_state"],
    "answer_text": resolved["answer_text"],
    "resolution": deepcopy(resolved["resolution"]),
    "base_revision": confirmation["base_revision"],
}]
check_schema_subset(integrated_confirmation, resolve("#/components/schemas/MealConfirmInput"))
answer = integrated_confirmation["resolved_questions"][0]
assert answer["question_id"] == pending["id"]
assert answer["answer_state"] == pending["answer_state"] == "unknown"
assert answer["answer_text"] == pending["answer_text"]
assert answer["base_revision"] == integrated_confirmation["base_revision"]
resolved_from_payload = deepcopy(pending)
for field in ("answer_state", "answer_text", "resolution"):
    resolved_from_payload[field] = answer[field]
check_manual_question_fixture(resolved_from_payload)
assert answer["resolution"]["kind"] == "manual_blocks"
assert answer["resolution"]["meal_revision"] == integrated_confirmation["base_revision"] + 1
assert all(integrated_confirmation["consumed_blocks"][block] is not None for block in pending["affected_blocks"])
manual_reference = next(case for case in golden["cases"] if case["id"] == "desglose_63")
assert integrated_confirmation["consumed_blocks"] == manual_reference["observed"]
integrated_case = {
    "targets": manual_reference["targets"],
    "observed": integrated_confirmation["consumed_blocks"],
    "confirmed": True,
    "unresolved_questions": [pending["code"]],
}
assert reference_arithmetic(integrated_case) is None, "unknown oil without resolution must block"
integrated_case["unresolved_questions"] = [] if resolved_from_payload["resolution"] else [pending["code"]]
assert reference_arithmetic(integrated_case) == manual_reference["expected_score"], "manual oil resolution must allow the reference score"

print(f"OK: {operations} operaciones, {len(API['components']['schemas'])} schemas, {len(examples)} ejemplos tipados y {len(golden['cases'])} casos sintéticos")
print("OK: confirm_meal de sync consistente y 2 comprobaciones integradas de aceite unknown/resolución manual")
print("Verificación del subconjunto utilizado y aritmética de referencia; no certificación completa OpenAPI ni tests de una app")

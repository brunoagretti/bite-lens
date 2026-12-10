# Contracts

[openapi.json](openapi.json) is the v0.2 reference contract (October 2026). It is a design artifact, not an implemented API. At [M0](../docs/06-roadmap.md#m0-repository-foundations) it is replaced by the contract that FastAPI generates ([D22](../docs/07-decisions.md#decision-log)).

Known differences from the v0.3 design, all resolved at M0:

- Block codes are `PT`, `GRASA` and `FRUTA` instead of `PROT`, `FAT` and `FRUIT` ([D21](../docs/07-decisions.md#decision-log)). File names, case IDs and validator messages are still in Spanish.
- Meal confirmation carries only block totals, without items, quantities and equivalence references.
- `/sync/*`, `/reminders` and `/reports/weekly` belong to features that v0.3 defers ([D14, D15](../docs/07-decisions.md#decision-log)). Their payloads are generic objects that are not checked.
- Adherence results expose the v0.2 numeric score, which v0.3 keeps only as an evaluation baseline. Verdict states and their several pending reasons are not modeled ([AI verdict](../docs/02-domain-and-scoring.md#ai-verdict)).

## Synthetic examples

| File | Purpose |
|---|---|
| [plan-sintetico.json](examples/plan-sintetico.json) | Targets per slot and variant. It represents no real prescription |
| [confirmacion-manual.json](examples/confirmacion-manual.json) | Known blocks confirmed without inventing nutrients |
| [pregunta-aceite.json](examples/pregunta-aceite.json) | Unknown oil that keeps the verdict pending |
| [pregunta-resuelta-manual.json](examples/pregunta-resuelta-manual.json) | The `unknown` answer is kept, and manual blocks resolve only the calculation |
| [sync-lote.json](examples/sync-lote.json) | Durable sync operation from the deferred offline design |
| [adherencia-casos.json](examples/adherencia-casos.json) | Eleven cases for the evaluation baseline ([worked example](../docs/02-domain-and-scoring.md#worked-example)) |

The snapshots, numbers and UUIDs are examples, with no real health data. `VEG_C` is not a canonical block: it is normalized to `CHO` once, before any computation.

## Validation

```sh
python3 scripts/validate_spec.py
```

Run it from the repository root. It checks internal references, unique operation IDs, path parameters, the schemas used by the examples, slot and variant relations, `min <= max` in targets, and the arithmetic of the synthetic cases. It also runs one integrated check: unknown oil without a resolution blocks the baseline, and a manual `FAT` resolution on a confirmed revision gives the reference value 63.

It does not certify the full OpenAPI or JSON Schema, and it implements neither the engine nor the question rules.

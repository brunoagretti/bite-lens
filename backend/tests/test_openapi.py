from bitelens.openapi import CONTRACT_PATH, render_openapi


def test_openapi_matches_checked_in_contract() -> None:
    assert CONTRACT_PATH.read_text(encoding="utf-8") == render_openapi(), (
        "Regenerate contracts/openapi.json with `uv run python -m bitelens.openapi`"
    )

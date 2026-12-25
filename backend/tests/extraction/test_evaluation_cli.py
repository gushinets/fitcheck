"""Offline evaluation must cover every selected case before reporting success."""

import importlib.util
import json
import pytest
from payment_evaluation import ROOT, cases


@pytest.fixture
def cli():
    spec = importlib.util.spec_from_file_location(
        "extraction_eval_cli", ROOT / "backend/scripts/evaluate_extraction.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("supplied_ids", [[], ["hourly-sales"]])
def test_missing_selected_response_is_a_cli_error(cli, tmp_path, capsys, supplied_ids):
    selected = ["hourly-sales", "dash-range"] if supplied_ids else ["hourly-sales"]
    path = tmp_path / "responses.json"
    path.write_text(
        json.dumps(
            [
                dict(id=c["id"], output=c["prepared"])
                for c in cases()
                if c["id"] in supplied_ids
            ]
        )
    )
    report = tmp_path / "report.json"
    with pytest.raises(SystemExit) as error:
        cli.main(
            [
                "--responses",
                str(path),
                "--case-ids",
                ",".join(selected),
                "--output",
                str(report),
            ]
        )
    assert error.value.code == 2
    assert "Missing responses" in capsys.readouterr().err
    assert not report.exists()


def test_complete_selected_response_is_scored(cli, tmp_path):
    case = next(c for c in cases() if c["id"] == "hourly-sales")
    path = tmp_path / "responses.json"
    path.write_text(json.dumps([dict(id=case["id"], output=case["prepared"])]))
    report = tmp_path / "report.json"
    assert (
        cli.main(
            [
                "--responses",
                str(path),
                "--case-ids",
                case["id"],
                "--output",
                str(report),
            ]
        )
        == 0
    )
    rows = json.loads(report.read_text())["results"]
    assert len(rows) == 1 and rows[0]["id"] == case["id"] and rows[0]["passed"] is True

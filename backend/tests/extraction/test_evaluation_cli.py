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
        ),
        encoding="utf-8",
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
    path.write_text(
        json.dumps([dict(id=case["id"], output=case["prepared"])]), encoding="utf-8"
    )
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
    rows = json.loads(report.read_text(encoding="utf-8"))["results"]
    assert len(rows) == 1 and rows[0]["id"] == case["id"] and rows[0]["passed"] is True


def test_live_path_uses_secret_settings_without_network(cli, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from uuid import UUID
    from pydantic import SecretStr
    from sqlalchemy.engine import Engine
    from fitcheck_backend import config
    from fitcheck_backend.extraction import ai

    settings = SimpleNamespace(
        database_url=SecretStr("postgresql://eval:dummy@127.0.0.1:9/eval"),
        open_ai_key=SecretStr("dummy-test-key"),
        pool_size=2,
        max_overflow=3,
        pool_timeout_seconds=5,
        statement_timeout_ms=15000,
    )
    owner = UUID("00000000-0000-0000-0000-000000000001")
    monkeypatch.setattr(config, "Settings", lambda: settings)
    for flag in ("FITCHECK_RUN_LIVE_EVAL", "FITCHECK_RUN_EXTRACTION_EVAL"):
        monkeypatch.setenv(flag, "1")
    monkeypatch.setenv("FITCHECK_EXTRACTION_EVAL_OWNER_ID", str(owner))
    monkeypatch.setattr(
        Engine,
        "connect",
        lambda *a, **k: pytest.fail("No database connections allowed"),
    )
    case = next(c for c in cases() if c["id"] == "dash-range")
    calls = []

    async def fake_extract(actual_settings, engine, actual_owner, source):
        calls.append((actual_settings, engine, actual_owner, source))
        return case["expected"]

    monkeypatch.setattr(ai, "extract_with_provider", fake_extract)
    assert (
        cli.main(
            [
                "--live",
                "--case-ids",
                case["id"],
                "--output",
                str(tmp_path / "report.json"),
            ]
        )
        == 0
    )
    assert len(calls) == 1
    actual_settings, engine, actual_owner, source = calls[0]
    assert (
        actual_settings is settings
        and actual_owner == owner
        and source == case["source"]
    )
    assert (
        engine.url.drivername == "postgresql+psycopg" and engine.url.database == "eval"
    )


def test_corpus_and_response_files_use_utf8_with_a_legacy_locale(
    cli, monkeypatch, tmp_path
):
    from pathlib import Path
    from payment_evaluation import history_sources, http_sources

    read_text, write_text = Path.read_text, Path.write_text

    def legacy_read(path, encoding=None, errors=None):
        return read_text(path, encoding=encoding or "cp1251", errors=errors)

    def legacy_write(path, data, encoding=None, errors=None, newline=None):
        return write_text(
            path, data, encoding=encoding or "cp1251", errors=errors, newline=newline
        )

    monkeypatch.setattr(Path, "read_text", legacy_read)
    monkeypatch.setattr(Path, "write_text", legacy_write)
    references = cases()
    assert any("тысяч рублей" in c["source"] for c in references)
    assert any("Бюджет" in c["source"] for c in history_sources())
    assert any("Бюджет" in c["source"] for c in http_sources())
    case = dict(references[0], id="проверка-€")
    monkeypatch.setattr(cli, "cases", lambda: [case])
    response = tmp_path / "responses.json"
    response.write_bytes(
        json.dumps(
            [dict(id=case["id"], output=case["prepared"])], ensure_ascii=False
        ).encode("utf-8")
    )
    report = tmp_path / "report.json"
    assert (
        cli.main(
            [
                "--responses",
                str(response),
                "--case-ids",
                case["id"],
                "--output",
                str(report),
            ]
        )
        == 0
    )
    row = json.loads(report.read_bytes().decode("utf-8"))["results"][0]
    assert row["id"] == case["id"] and row["passed"] is True

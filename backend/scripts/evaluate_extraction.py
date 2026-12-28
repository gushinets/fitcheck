"""Opt-in DEV-1054 semantic evaluation. Default/list and file scoring are offline."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from payment_evaluation import (
    cases,
    history_sources,
    http_sources,
    public_payment,
    assess_public,
)
from fitcheck_backend.extraction.ai import TextDraft
from fitcheck_backend.extraction.payment import validate_payment
from fitcheck_backend.llm.errors import LlmError


def require_live_permission(ids):
    if (
        os.environ.get("FITCHECK_RUN_LIVE_EVAL") != "1"
        or os.environ.get("FITCHECK_RUN_EXTRACTION_EVAL") != "1"
        or not ids
    ):
        raise ValueError(
            "Paid evaluation requires BOTH opt-in flags and explicit case IDs; obtain separate user permission first."
        )


def assess(case, output):
    try:
        parsed = TextDraft.model_validate(output)
        validate_payment(parsed.payment, case["source"])
        value = public_payment(parsed.payment)
    except ValueError:
        return dict(id=case["id"], contractValid=False, passed=False)
    return dict(contractValid=True, **assess_public(case, value))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--corpus", choices=["curated", "history", "http"], default="curated"
    )
    parser.add_argument("--case-ids", default="")
    parser.add_argument(
        "--responses",
        type=Path,
        help="Offline JSON list of {id,output} raw structured replies",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="PAID; separate permission, both opt-in flags and IDs required",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    references = {"curated": cases, "history": history_sources, "http": http_sources}[
        args.corpus
    ]()
    ids = [part.strip() for part in args.case_ids.split(",") if part.strip()]
    selected = [c for c in references if c["id"] in ids] if ids else references
    if set(ids) - {c["id"] for c in selected}:
        parser.error("Unknown case ID")
    results = []
    if args.live:
        if args.responses:
            parser.error("Choose live OR offline responses")
        try:
            require_live_permission(ids)
        except ValueError as exc:
            parser.error(str(exc))
        from fitcheck_backend.storage.database import create_engine
        from fitcheck_backend.config import Settings
        from fitcheck_backend.extraction.ai import extract_with_provider

        settings = Settings()
        if (
            not settings.open_ai_key
            or not settings.database_url
            or not os.environ.get("FITCHECK_EXTRACTION_EVAL_OWNER_ID")
        ):
            parser.error(
                "Live evaluation requires provider credentials, the configured ledger database, and an existing evaluation owner ID"
            )
        owner = UUID(os.environ["FITCHECK_EXTRACTION_EVAL_OWNER_ID"])
        engine = create_engine(settings)
        try:
            for case in selected:
                # Only original text reaches the model; reference/prepared outputs never do.
                try:
                    value = asyncio.run(
                        extract_with_provider(settings, engine, owner, case["source"])
                    )
                except LlmError as error:
                    results.append(dict(id=case["id"], passed=False, error=error.code))
                else:
                    results.append(assess_public(case, value))
        finally:
            engine.dispose()
    elif args.responses:
        supplied = json.loads(args.responses.read_text(encoding="utf-8"))
        mapping = {row["id"]: row["output"] for row in supplied}
        if set(mapping) - {c["id"] for c in references}:
            parser.error("Response contains an unknown case ID")
        missing = {c["id"] for c in selected} - set(mapping)
        if missing:
            parser.error(
                "Missing responses for selected cases: " + ", ".join(sorted(missing))
            )
        for case in selected:
            results.append(assess(case, mapping[case["id"]]))
    else:
        print(
            json.dumps(
                [
                    dict(
                        id=c["id"],
                        scope="curated-gold"
                        if "expected" in c
                        else "historical-reference",
                    )
                    for c in selected
                ],
                ensure_ascii=False,
            )
        )
        return 0
    report = dict(
        mode="live-production-pipeline"
        if args.live
        else "supplied-responses-not-live-accuracy",
        results=results,
    )
    serialized = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(serialized, encoding="utf-8")
    else:
        print(serialized)
    return 1 if any(row.get("passed") is False for row in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())

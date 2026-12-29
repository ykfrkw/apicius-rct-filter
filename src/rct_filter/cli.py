"""Purpose: Run the interactive score and offline split commands.
Inputs: Command arguments, a local file or result folder and the user's Jev key.
Outputs: English progress and diagnostics, exit status and local exports.
Depends: engine modules, argparse, decimal and Python standard library.
"""

import argparse
import csv
import sys
from dataclasses import asdict, replace
from decimal import ROUND_CEILING, Decimal, DecimalException, InvalidOperation
from pathlib import Path

from . import recipe
from .budget import USD_PER_INPUT_TOKEN, Budget, estimate
from .deduplicate import deduplicate
from .eligibility import has_abstract
from .jev_client import JevClient
from .lookup import lookup
from .output import save_results
from .parsers import parse
from .scoring import score_records
from .split import validate_probability
from .state import FileStore, Import, InputError, write_json
from .terminal import interrupt, progress, summary
from .transport import HttpsTransport, Transport


def _arguments(arguments):
    parser = argparse.ArgumentParser(prog="rct-filter")
    commands = parser.add_subparsers(dest="command", required=True)
    score = commands.add_parser("score", help="Score a file or resume a saved run.")
    score.add_argument("file", type=Path)
    score.add_argument("--output", type=Path)
    score.add_argument(
        "--yes", action="store_true", help="Accept the estimate without prompting."
    )
    score.add_argument(
        "--max-usd",
        default="1.00",
        help="Total spending limit for this folder (default 1.00).",
    )
    score.add_argument(
        "--no-lookup", action="store_true", help="Skip PubMed and Crossref."
    )
    score.add_argument(
        "--retry-uncertain",
        action="store_true",
        help="Resend uncertain requests. This may incur a second charge.",
    )
    score.add_argument(
        "--score-titles",
        action="store_true",
        help="Also score records without an abstract, from the title alone. "
        "By default all of them are kept for screening.",
    )
    split = commands.add_parser("split", help="Select records without rescoring.")
    split.add_argument("folder", type=Path)
    choice = split.add_mutually_exclusive_group(required=True)
    choice.add_argument("--cutoff", type=float)
    choice.add_argument("--all", action="store_true")
    split.add_argument(
        "--complete-search", choices=("yes", "no", "unknown"), default="unknown"
    )
    return parser.parse_args(arguments)


def _split(options) -> int:
    if options.cutoff is not None:
        try:
            validate_probability(options.cutoff)
        except ValueError:
            raise InputError("Choose a cutoff from 0 to 1.") from None
    folder = options.folder
    imported = Import.read(folder)
    store = FileStore.open(folder, imported)
    totals = save_results(
        folder,
        imported,
        store,
        store.snapshot(imported),
        options.cutoff,
        options.complete_search,
    )
    print(
        f"To screening {totals.to_screen:,} incl. {totals.held:,} held · Left out {totals.below:,}"
    )
    print("Next: import for-screening.ris into your screening tool.")
    return 0


def _import(options, folder, transport):
    content = options.file.read_bytes()
    if (folder / "state.json").is_file():
        return Import.read(folder, content), True
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise InputError("Choose an empty --output folder or a saved run.")
    parsed = parse(content, options.file.name)
    unreadable = [item.row for item in parsed.unreadable_records]
    unused = [item.row for item in parsed.unused]
    for label, numbers in (
        ("Unreadable records at lines", unreadable),
        ("Lines not used", unused),
    ):
        if numbers:
            print(f"{label}: " + ", ".join(map(str, numbers)), file=sys.stderr)
    if not parsed.rows:
        raise InputError("No readable records. Check the file format and try again.")
    records = deduplicate(parsed.rows)
    result = None
    if not options.no_lookup:
        result = lookup(records, transport)
        records = result.records
    return Import.create(
        content, len(parsed.rows), records, result, unreadable, unused
    ), False


def _score(options, transport: Transport) -> int:
    try:
        limit = Decimal(options.max_usd)
        if not limit.is_finite() or limit < 0:
            raise InvalidOperation
    except InvalidOperation:
        raise InputError("Use a finite, non-negative amount for --max-usd.") from None
    if not options.file.is_file():
        raise InputError("File not found. Check the file name and try again.")
    try:
        client = JevClient(transport=transport)
    except ValueError:
        raise InputError("Set TYPESAFE_AI_API_KEY, then run this again.") from None

    folder = options.output or options.file.with_name(options.file.stem + "-rct")
    imported, resume = _import(options, folder, transport)
    store = (
        FileStore.open(folder, imported, recover=True)
        if resume
        else FileStore(folder / "checkpoints")
    )
    if options.score_titles:
        # A resumed folder keeps this choice, and may add it later.
        imported = replace(imported, score_titles=True)
    snapshot = store.snapshot(imported)
    eligible = {"failed", "not_scored"}
    if options.retry_uncertain:
        eligible.add("uncertain")
    pending = [item for item in snapshot.records if item.hold_reason in eligible]
    titles = sum(not has_abstract(item) for item in pending)
    held = len(snapshot.records) - len(snapshot.scores) - len(pending)
    duplicates = imported.rows - len(snapshot.records)
    for source, missing in imported.unavailable.items():
        if missing:
            print(
                f"{source}: {len(missing):,} records could not be checked.",
                file=sys.stderr,
            )
    print(
        f"{imported.rows:,} imported · "
        f"{duplicates:,} {'duplicate' if duplicates == 1 else 'duplicates'} merged · "
        f"{held:,} held"
    )
    tokens = sum(
        estimate(recipe.request_body(item.title, item.abstract)) for item in pending
    )
    cost = tokens * USD_PER_INPUT_TOKEN
    remaining = limit - store.tokens * USD_PER_INPUT_TOKEN
    if pending:
        rounded = cost.quantize(Decimal("0.01"), rounding=ROUND_CEILING)
        extra = f", {titles:,} of them by title alone" if titles else ""
        message = (
            f"{len(pending):,} to score{extra}. Estimated cost: up to ${rounded:.2f}."
        )
        if cost > remaining:
            print(message)
            raise InputError(
                "Estimate exceeds the remaining --max-usd limit. No requests sent to Jev."
            )
        if options.yes:
            print(message)
        elif input(message + " Continue? [y/N] ").strip().lower() not in {"y", "yes"}:
            print("Scoring cancelled. No requests sent to Jev.")
            return 0
    if not resume:
        store.folder.mkdir(parents=True, mode=0o700)
    else:
        imported = replace(imported, resumed_ids=tuple(snapshot.scores))
    write_json(folder / "state.json", asdict(imported))

    run = snapshot
    if pending:
        budget = Budget(sys.maxsize, remaining)
        try:
            with interrupt() as stop:
                store = replace(store, progress=progress(len(pending)))
                run = score_records(
                    imported.records,
                    store,
                    client,
                    budget,
                    stop=stop,
                    retry_uncertain=options.retry_uncertain,
                    with_titles=imported.score_titles,
                )
                run = replace(run, title_scores=snapshot.title_scores)
        except KeyboardInterrupt:
            save_results(folder, imported, store, store.snapshot(imported))
            raise
        if stop.is_set():
            run = replace(run, stopped="cancelled")
    save_results(folder, imported, store, run)
    if run.stopped == "cancelled":
        raise KeyboardInterrupt
    if run.stopped:
        messages = {
            "wrong_model": "Jev returned a different model version. Try again when the expected version is available.",
            "refused": "Jev refused the request. Check your API key and account.",
            "budget": "Scoring reached the --max-usd limit.",
            "unavailable": "Scoring stopped, but your list is saved. Run the same command to resume.",
        }
        raise InputError(messages[run.stopped])
    if not run.scores:
        if all(item.hold_reason == "no_abstract" for item in run.records):
            raise InputError(
                "No abstracts found. Add them to the list, then upload it again."
            )
        raise InputError("No records scored. Check the hold reasons in all-scores.csv.")
    summary(folder, run.scores)
    return 0


def main(arguments=None, *, transport: Transport | None = None) -> int:
    try:
        options = _arguments(arguments)
        if options.command == "split":
            return _split(options)
        return _score(options, transport or HttpsTransport())
    except KeyboardInterrupt:
        print("\nInterrupted. Run the same command to resume.", file=sys.stderr)
        return 130
    except InputError as error:
        print(error, file=sys.stderr)
    except EOFError:
        print("No confirmation received. Scoring cancelled.", file=sys.stderr)
    except OSError:
        print(
            "Cannot read or write files. Check paths, permissions and disk space.",
            file=sys.stderr,
        )
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        DecimalException,
        RecursionError,
        csv.Error,
    ):
        print(
            "Invalid input or damaged saved results. Check the file and output folder.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())

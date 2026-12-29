"""Purpose: Persist an immutable import and atomic per-reference checkpoints.
Inputs: Local output folder, parsed records, lookup metadata and scoring events.
Outputs: Resumable records, spending to date and scores for offline selection.
Depends: eligibility, records, scoring, recipe, jev_client, split and Python standard library.
"""

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import recipe
from .eligibility import is_title_only
from .jev_client import Score
from .records import SourceRow, UniqueRecord
from .scoring import Checkpoint, Run
from .split import validate_probability


class InputError(Exception):
    """A diagnostic suitable for display without disclosing input content."""


def write_text(path: Path, text: str) -> None:
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False
    ) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(text)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def write_json(path: Path, payload: dict) -> None:
    write_text(
        path, json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )


def _record(fields: dict) -> UniqueRecord:
    rows = tuple(
        SourceRow(**{**row, "authors": tuple(row["authors"])}) for row in fields["rows"]
    )
    record = UniqueRecord(**{**fields, "rows": rows})
    if type(record.id) is not int or record.id < 1 or not rows:
        raise ValueError("Invalid reference")
    return record


@dataclass(frozen=True, slots=True)
class Import:
    digest: str
    recipe_id: str
    created_at: str
    rows: int
    records: tuple[UniqueRecord, ...]
    lookup_enabled: bool
    sources: dict[str, dict[str, int]]
    unavailable: dict[str, list[int]]
    notices: dict[str, int]
    unreadable: list[int]
    resumed_ids: tuple[int, ...] = ()
    unused: tuple[int, ...] = ()
    # Whether records without an abstract are scored by title instead of always kept.
    score_titles: bool = False

    @classmethod
    def create(cls, content, rows, records, result, unreadable, unused=()):
        sources = {}
        if result:
            for fields in result.provenance.values():
                for name, provider in fields.items():
                    if provider != "input":
                        sources.setdefault(provider, Counter())[name] += 1
        return cls(
            hashlib.sha256(content).hexdigest(),
            recipe.recipe_id,
            datetime.now(UTC).isoformat(),
            rows,
            records,
            result is not None,
            {provider: dict(counts) for provider, counts in sources.items()},
            {name: sorted(ids) for name, ids in result.unavailable.items()}
            if result
            else {},
            dict(Counter(item.status for item in result.notices.values()))
            if result
            else {},
            unreadable,
            unused=tuple(unused),
        )

    @classmethod
    def read(cls, folder: Path, content: bytes | None = None) -> "Import":
        path = folder / "state.json"
        if not path.is_file():
            raise InputError("No saved scores here. Run rct-filter score first.")
        fields = json.loads(path.read_text(encoding="utf-8"))
        if (
            content is not None
            and fields["digest"] != hashlib.sha256(content).hexdigest()
        ):
            raise InputError(
                "The input file has changed. Choose a new --output folder."
            )
        if fields["recipe_id"] != recipe.recipe_id:
            raise InputError(
                "Scoring conditions have changed. Choose a new --output folder."
            )
        records = tuple(_record(item) for item in fields.pop("records"))
        if not records or len({item.id for item in records}) != len(records):
            raise ValueError("Invalid saved records")
        for name in ("resumed_ids", "unused"):
            fields[name] = tuple(fields.get(name, ()))
        return cls(records=records, **fields)


def _decode(fields: dict, record: UniqueRecord) -> Checkpoint:
    if fields["score"] is not None:
        fields["score"] = Score(**fields["score"])
        validate_probability(fields["score"].value)
        if fields["score"].model != recipe.MODEL:
            raise ValueError("Unexpected model")
    if fields["scored_at"]:
        fields["scored_at"] = datetime.fromisoformat(fields["scored_at"])
    saved = Checkpoint(**fields)
    if saved.status not in {"scored", "sending", "not_scored", "uncertain", "failed"}:
        raise ValueError("Invalid checkpoint status")
    if (saved.status == "scored") != bool(saved.score) or (
        saved.score and not saved.scored_at
    ):
        raise ValueError("Incomplete score")
    if (
        saved.signature != recipe.fingerprint(record.title, record.abstract)
        or saved.doi != record.doi
        or saved.pmid != record.pmid
        or type(saved.tokens) is not int
        or saved.tokens < 0
    ):
        raise ValueError("Checkpoint does not match reference")
    return saved


@dataclass(frozen=True, slots=True)
class FileStore:
    folder: Path
    entries: dict[int, Checkpoint] = field(default_factory=dict)
    prior_tokens: Counter[int] = field(default_factory=Counter)
    progress: Callable[[], None] | None = None

    @classmethod
    def open(
        cls, folder: Path, imported: Import, *, recover: bool = False
    ) -> "FileStore":
        directory = folder / "checkpoints"
        if not directory.is_dir() or directory.is_symlink():
            raise InputError("Missing or invalid checkpoint folder.")
        store = cls(directory)
        for record in imported.records:
            path = directory / f"{record.id}.json"
            if not path.exists():
                continue
            fields = json.loads(path.read_text(encoding="utf-8"))
            prior = fields.pop("prior_tokens")
            if type(prior) is not int or prior < 0:
                raise ValueError("Invalid previous usage")
            store.prior_tokens[record.id] = prior
            saved = _decode(fields, record)
            store.entries[record.id] = saved
            if recover and saved.status == "sending":
                store.save(record.id, replace(saved, status="uncertain"))
        return store

    @property
    def tokens(self) -> int:
        return self.prior_tokens.total() + sum(
            saved.tokens for saved in self.entries.values()
        )

    def load(self, record_id: int) -> Checkpoint | None:
        return self.entries.get(record_id)

    def reusable(self, signature: str) -> tuple[Checkpoint, ...]:
        # A folder holds one list. Resumption uses its own checkpoints only.
        return ()

    def save(self, record_id: int, checkpoint: Checkpoint) -> None:
        previous = self.load(record_id)
        prior = self.prior_tokens[record_id]
        if previous and checkpoint.status == "sending":
            prior += previous.tokens
        fields = asdict(checkpoint)
        fields["prior_tokens"] = prior
        if checkpoint.scored_at:
            fields["scored_at"] = checkpoint.scored_at.isoformat()
        write_json(self.folder / f"{record_id}.json", fields)
        self.entries[record_id] = checkpoint
        self.prior_tokens[record_id] = prior
        if (
            self.progress
            and previous
            and previous.status == "sending"
            and checkpoint.status != "sending"
        ):
            self.progress()

    def snapshot(self, imported: Import) -> Run:
        records, scores, title_scores = [], {}, {}
        for record in imported.records:
            saved = self.load(record.id)
            is_title = is_title_only(record)
            if is_title and not imported.score_titles:
                if saved and saved.score:
                    title_scores[record.id] = saved.score.value
                records.append(replace(record, hold_reason="no_abstract"))
                continue
            reason = "not_scored" if is_title else record.hold_reason or "not_scored"
            if saved and saved.score:
                scores[record.id] = saved.score.value
                reason = None
            elif saved:
                reason = "uncertain" if saved.status == "sending" else saved.status
            records.append(replace(record, hold_reason=reason))
        return Run(tuple(records), scores, None, title_scores)

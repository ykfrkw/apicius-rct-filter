"""Purpose: Pin the validated trial question and exact serialization.
Inputs: Unmodified title and abstract.
Outputs: Request bytes and SHA-256 identifiers for scoring and reuse.
Depends: Python standard library.
"""

import hashlib
import json

MODEL = "jev-1.16.0"
RECOMMENDED_CUTOFF = 0.12
# (missed, trial reports) once the validation is published. None hides the recommendation.
ACCURACY: tuple[int, int] | None = None
_QUESTION = {
    "trial": {
        "type": "noul",
        "instructions": "Is this a report of a randomized trial in humans?",
        "criteria": {
            "true": (
                "People, or groups of people, were allocated at random to the "
                "interventions or treatment periods compared, and the record reports "
                "that trial. Secondary analyses and follow-ups of one trial count."
            ),
            "false": (
                "Allocation was not random or was quasi-random; the subjects were "
                "animals, cells or cadavers; or the record is a review or meta-analysis "
                "of trials, or a protocol without results."
            ),
        },
    }
}
_FIXED = json.dumps({"model": MODEL, "questions": _QUESTION})
recipe_id = hashlib.sha256(_FIXED.encode()).hexdigest()


def request_body(title: str | None, abstract: str | None) -> bytes:
    state = {"title": title or "", "abstract": abstract or ""}
    return json.dumps({"model": MODEL, "state": state, "questions": _QUESTION}).encode()


def fingerprint(title: str | None, abstract: str | None, version: str = MODEL) -> str:
    fields = (title or "", abstract or "", recipe_id, version)
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def question() -> dict:
    """Return the trial question without exposing mutable recipe state."""
    return json.loads(_FIXED)["questions"]["trial"]

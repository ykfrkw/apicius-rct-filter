"""Purpose: Unify notation so that spelling alone never separates one report.
Inputs: Case-folded text from titles or abstracts sharing an identifier.
Outputs: Comparison text only, never text to send, display or export.
Depends: Python standard library.
"""

import re
from unicodedata import normalize

_LETTERS = str.maketrans(
    {
        "α": "alpha",
        "β": "beta",
        "γ": "gamma",
        "δ": "delta",
        "ε": "epsilon",
        "ζ": "zeta",
        "η": "eta",
        "θ": "theta",
        "ι": "iota",
        "κ": "kappa",
        "λ": "lambda",
        "μ": "mu",
        "ν": "nu",
        "ξ": "xi",
        "ο": "omicron",
        "π": "pi",
        "ρ": "rho",
        "σ": "sigma",
        "ς": "sigma",
        "τ": "tau",
        "υ": "upsilon",
        "φ": "phi",
        "χ": "chi",
        "ψ": "psi",
        "ω": "omega",
        "æ": "ae",
        "œ": "oe",
        "ø": "o",
        "đ": "d",
        "ð": "d",
        "ł": "l",
        "ı": "i",
        "&": " and ",
        **dict.fromkeys("'’‘‛`´ʼʹ′", ""),
        **dict.fromkeys("‐‑‒−", "-"),
    }
)
# Both spellings pass through the same rules, so the results need not be words.
_RULES = tuple(
    (re.compile(pattern), replacement)
    for pattern, replacement in (
        (r"\bvs\b\.?", "versus"),
        (r"man(?:oe|e)uv(?:re|er)", "maneuver"),
        (r"programme(?=s?\b)", "program"),
        (r"\bgrey", "gray"),
        (r"ogue(?=s?\b)", "og"),
        (r"([bt])re(?=s?\b)", r"\1er"),
        (r"([bt])red\b", r"\1ered"),
        (r"sulph", "sulf"),
        (r"leuc(?=[oa])", "leuk"),
        (r"ageing", "aging"),
        (r"dgement", "dgment"),
        (r"aluminium", "aluminum"),
        (r"neurone(?=s?\b)", "neuron"),
        (r"defence", "defense"),
        (r"licence", "license"),
        (r"practis", "practic"),
        (r"mould", "mold"),
        # Fetal and fatal differ by one letter, which otherwise passes as a typo.
        (r"\bfo?et(?=al|us)", "fetus"),
        (r"ae|oe", "e"),
        # The number four must stay distinct from the word for.
        (r"(?<!f)our", "or"),
        # A letter on its own is a name, as in protein Z and protein S.
        (r"(?<=\w)z|z(?=\w)", "s"),
        (r"ll", "l"),
    )
)


def unify(folded: str) -> str:
    text = folded
    if not text.isascii():
        text = re.sub(r"μ(?=g\b)", "mc", text)
        # Marks above U+036F can distinguish letters, as in Japanese.
        text = re.sub("[\u0300-\u036f]", "", normalize("NFD", text))
        text = normalize("NFC", text)
    text = text.translate(_LETTERS)
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text

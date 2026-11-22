"""Verify step: every number in a finding's text must appear in its evidence."""
import re

NUM = re.compile(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?")


def _walk(x, out: set):
    if isinstance(x, bool) or x is None:
        return
    if isinstance(x, (int, float)):
        v = float(x)
        for y in (v, round(v, 1), round(v, 2), round(v), v * 100, round(v * 100, 1), round(v * 100)):
            out.add(round(y, 2))
    elif isinstance(x, str):
        for m in NUM.findall(x):
            _walk(float(m.replace(",", "")), out)
    elif isinstance(x, dict):
        for k, v in x.items():
            _walk(k, out)
            _walk(v, out)
    elif isinstance(x, (list, tuple)):
        for v in x:
            _walk(v, out)


def allowed_numbers(evidence) -> set:
    out: set = set()
    _walk(evidence, out)
    return out


def check(texts: list[str], evidence) -> list[str]:
    """Return the numbers in texts that are not supported by evidence (empty list = verified)."""
    allowed = allowed_numbers(evidence)
    bad = []
    for t in texts:
        for m in NUM.findall(t or ""):
            v = float(m.replace(",", ""))
            if 2000 <= v <= 2100 and v == int(v):  # calendar years
                continue
            if not any(abs(v - a) <= max(0.011, 0.005 * abs(a)) for a in allowed):
                bad.append(m)
    return bad


# Words and phrases that suggest wrongdoing. Findings describe patterns only, so any of these
# sends the draft back for a rewrite. Matched case-insensitively on word boundaries.
INSINUATING = [
    r"(?:un)?fairness", r"unfair\w*", r"corrupt\w*", r"suspic\w*", r"suspect\w*", r"fraud\w*", r"scam\w*", r"rigg?ed",
    r"kick-?backs?", r"brib\w*", r"illegal\w*", r"illicit", r"misuse\w*", r"misappropriat\w*",
    r"irregular\w*", r"embezzl\w*", r"favou?rit\w*", r"collu\w*", r"nexus", r"siphon\w*", r"loot\w*",
    r"wrong-?doing", r"crony\w*", r"nepotis\w*", r"shady", r"dubious", r"questionable", r"scandal\w*",
    r"cartel\w*", r"abus\w*", r"inflated", r"overpric\w*", r"red flags?", r"malpractice\w*",
    r"rais\w* (?:serious )?(?:questions|concerns|eyebrows)", r"cause for concern", r"concerning",
    r"preferred (?:contractor|vendor|supplier|bidder)s?", r"long-standing relationships?", r"close ties",
    r"concentration of power", r"monopol\w*", r"(?:not properly|improperly|poorly) (?:planned|managed|spent|handled)",
    r"mismanag\w*", r"wasteful\w*", r"waste of (?:public )?(?:money|funds)",
]
_INSINUATING = re.compile(r"\b(?:" + "|".join(INSINUATING) + r")\b", re.IGNORECASE)


def insinuations(texts: list[str]) -> list[str]:
    """Return the insinuating words or phrases found in texts (empty list = clean)."""
    found = []
    for t in texts:
        for m in _INSINUATING.finditer(t or ""):
            w = m.group(0).lower()
            if w not in found:
                found.append(w)
    return found


def mentions_entity(texts: list[str], entity: dict) -> bool:
    """The title or first paragraph must name the ward or budget head the finding is about."""
    blob = " ".join(texts).lower()
    label = entity["label"].lower()
    words = [w for w in re.findall(r"[a-z]{4,}", label)][:3]
    return entity["key"].lower() in blob or label in blob or (words and all(w in blob for w in words))

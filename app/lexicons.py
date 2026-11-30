"""Loads app/lexicons.json (shared with the browser extension)."""
import json
from pathlib import Path

LEXICON_PATH = Path(__file__).with_name("lexicons.json")
RAW = json.loads(LEXICON_PATH.read_text(encoding="utf-8"))

TOXIC: dict = RAW["toxic"]
FRIENDLY: dict = RAW["friendly"]
CONTEXT_DEPENDENT: dict = {k: v for k, v in RAW["context_dependent"].items()
                           if not k.startswith("_")}
NEGATORS = set(RAW["negators"])
NEGATION_BREAKERS = set(RAW["negation_breakers"])
NEGATION_CANCEL_BEFORE = set(RAW["negation_cancel_before"])
NEGATION_CANCEL_AFTER = set(RAW["negation_cancel_after"])
INTENSIFIERS = set(RAW["intensifiers"])
ARTICLES = set(RAW["articles"])
SECOND_PERSON = set(RAW["second_person"])
THIRD_PERSON = set(RAW["third_person"])
FIRST_PERSON = set(RAW["first_person"])
INHERENTLY_TARGETED = set(RAW["inherently_targeted"])
REPORTING_VERBS = set(RAW["reporting_verbs"])
RECLAIM_GROUPS = sorted({g for v in CONTEXT_DEPENDENT.values() for g in v["reclaimed_by"]})

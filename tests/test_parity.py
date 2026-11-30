"""The browser extension (extension/scorer.js) must score exactly like the
Python app. Needs Node.js on PATH; skipped otherwise."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.scorer import score_post

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "tests" / "parity_cases.json").read_text(encoding="utf-8"))


def test_extension_lexicons_in_sync():
    js = (ROOT / "extension" / "lexicons.js").read_text(encoding="utf-8")
    payload = js.split("globalThis.VC_LEXICONS = ", 1)[1].rsplit(";", 1)[0]
    assert json.loads(payload) == json.loads((ROOT / "app" / "lexicons.json").read_text(encoding="utf-8")), \
        "Run: python scripts/sync_extension.py"


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_js_scorer_matches_python():
    res = subprocess.run(["node", str(ROOT / "tests" / "parity_run.mjs")],
                         capture_output=True, text=True, encoding="utf-8", check=True)
    js_out = json.loads(res.stdout)
    for case, js in zip(CASES, js_out):
        py = score_post(case["text"], case.get("is_reply", False), case.get("self_identity")).to_dict()
        where = f"case {case['text']!r}"
        for k in ("hostile", "friendly", "context_flag", "mentions"):
            assert py[k] == js[k], f"{k} differs on {where}: py={py[k]} js={js[k]}"
        for k in ("toxic_weight", "friendly_weight", "toxicity", "friendliness"):
            assert py[k] == pytest.approx(js[k], abs=1e-9), f"{k} differs on {where}"
        strip = lambda ms: [(m["term"], m["category"], round(m["weight"], 9), m["target"],
                             m["negated"], m["intensified"], m["quote"], tuple(m["notes"])) for m in ms]
        assert strip(py["matches"]) == strip(js["matches"]), f"matches differ on {where}"

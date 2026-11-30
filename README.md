# VibeCheck

Estimates **toxicity** and **friendliness** (share of a Bluesky user's posts that are hostile / friendly)
plus **activity statistics**, with the example posts behind each number. No pretrained models:
a weighted dictionary plus a rule layer, aggregated with a Bayesian model.

Two ways to use it:
- **Web app** (`app/`) — FastAPI + SQLite + a dashboard. Stores what you analyze so you can delete it.
- **Chrome extension** (`extension/`) — scores any Bluesky user right in the browser. Stores nothing.

## Run the web app

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8765
```
Open http://localhost:8765, then type a Bluesky handle and click **Analyze**, or click **Load demo users** (offline).

## Load the extension

1. Chrome → `chrome://extensions` → turn on **Developer mode**.
2. **Load unpacked** → pick the `extension` folder.
3. Open any profile on bsky.app and click **VibeCheck** (bottom right), or use the toolbar popup with any handle.

## Tests

```powershell
.venv\Scripts\python -m pytest -q
```
`tests/test_parity.py` runs the JavaScript scorer (needs Node.js) and the Python scorer on the same
cases and fails if they disagree. **Edit the word lists only in `app/lexicons.json`**, then run
`python scripts/sync_extension.py` to copy them into the extension.

## Layout

| Path | Role |
|---|---|
| `app/bluesky.py` | Bluesky public-API ingestion, pagination, rate-limit back-off, reply context |
| `app/db.py` | SQLite storage, delete-my-data, opt-in self-identification |
| `app/lexicons.json` | All word lists and rule words (shared with the extension) |
| `app/scorer.py` | Post scorer: rules for negation, intensifiers, targeting, quotes, context-dependent terms |
| `app/profile.py` | Beta-binomial rates with 90% credible intervals, activity stats, trends |
| `app/main.py`, `app/static/index.html` | API and dashboard |
| `extension/` | Chrome extension: `scorer.js` (port of scorer.py), `analyze.js`, `panel.js`, `content.js`, `popup.*` |
| `tests/` | Rule tests and the Python/JavaScript parity test |

## How a score is made

1. **Each post** gets a toxic weight and a friendly weight: the sum of matched terms after the rules.
   - **Negation:** a negator up to 3 words before the term cancels it. It doesn't reach across a comma, period or "but". "Not only" doesn't negate, and neither does "can't thank you enough".
   - **Intensifiers:** "so" / "such a" / ALL CAPS multiply the weight by 1.5.
   - **Targeting** (toxic terms only): aimed at *you* or an @mention ×1.3, at a third person ×1.0, at oneself ×0.4, at a thing ×0.5.
   - **Quotes:** reported speech (`she said "…"`) and `>` quotes count 0. Short scare quotes count normally, except a friendly word in scare quotes, which counts 0 as likely sarcasm.
   - **Context-dependent terms:** spellings reclaimed within a community (see `context_dependent` in the lexicon) count at half weight and are flagged. If you mark your own profile with that community, non-hostile uses count 0. Hostile uses always count in full. Identity is only ever self-declared by the account owner, never inferred.
2. A post is **hostile** if its toxic weight is ≥ 2, and **friendly** if its friendly weight is ≥ 2. Replies and @mentions add a little to the friendly weight only when the post already has friendly words.
3. **Per user:** the share of hostile posts uses a Beta-binomial model, with the prior centred on the population average. You get a posterior mean and a 90% credible range, so users with few posts stay near the average and get a wide range. The population average comes from real (non-demo) users once there are ≥ 5 of them; until then it's a default guess (5% hostile, 25% friendly).
4. **Activity** is reported as statistics (posts per week, weeks active, gaps, usual hour in your time zone), not as a score.

## Limitations

- The word lists are starters and the weights are guesses until tuned on hand-labeled posts.
- A word list can't detect sarcasm, coded language, or banter between friends.
- The text of the post being replied to is stored and shown, but the scorer doesn't use it yet.
- No login yet, so "visible only to yourself" isn't enforced, and self-identification can be set on any profile in the web app.
- The extension scores anyone. It shows only an estimate, stores nothing, and calls only Bluesky's public API.

from app.profile import activity_stats, beta_posterior, parse_ts
from app.scorer import score_post


def terms(text, **kw):
    return {m.term: m for m in score_post(text, **kw).matches}


def test_targeted_beats_untargeted():
    assert score_post("you are an idiot").hostile
    assert not score_post("this movie is stupid").hostile


def test_negation():
    assert score_post("you're not an idiot").toxic_weight == 0
    assert score_post("not great").friendly_weight == 0


def test_negation_respects_clauses_and_exceptions():
    assert terms("not only wrong, but an idiot")["idiot"].weight > 0
    assert score_post("can't thank you enough").friendly


def test_obfuscation():
    assert "idiot" in terms("what an idi0t")
    assert "fuck off" in terms("f*ck off")
    assert "stupid" in terms("stuuuupid")


def test_word_boundaries_and_urls():
    assert terms("Scunthorpe classic assessment") == {}
    assert terms("see https://stupid.example.com/idiot") == {}


def test_longest_match_wins_across_lexicons():
    t = terms("I hope you die")
    assert "hope you die" in t and "hope you" not in t


def test_reported_speech_ignored_but_scare_quotes_handled():
    assert score_post('she said "you idiot" to me').toxic_weight == 0
    assert score_post('what a "great" idea').friendly_weight == 0
    assert terms('you "genius" moron')["moron"].weight > 0


def test_intensifier_and_caps():
    assert score_post("you're SO stupid").toxic_weight > score_post("you're stupid").toxic_weight


def test_reply_bonus_needs_friendly_words():
    assert score_post("ok", is_reply=True).friendly_weight == 0
    assert score_post("thanks", is_reply=True).friendly_weight > score_post("thanks").friendly_weight


def test_context_dependent_terms():
    casual = "that was my nigga at the game lol"
    assert score_post(casual).context_flag == "context-dependent"
    assert 0 < score_post(casual).toxic_weight < 3
    assert score_post(casual, self_identity=["Black"]).toxic_weight == 0
    # hostile use counts in full regardless of self-identification
    assert score_post("you stupid nigga", self_identity=["Black"]).hostile
    assert score_post("nigger").hostile


def test_bayesian_shrinkage():
    few, many = beta_posterior(2, 2, 0.05), beta_posterior(200, 200, 0.05)
    assert few["score"] < many["score"]
    assert (few["high"] - few["low"]) > (many["high"] - many["low"])


def test_activity_timezone():
    t = [parse_ts("2026-01-01T03:00:00Z")]
    assert activity_stats(t, "America/New_York")["peak_hour"] == 22
    assert activity_stats(t, None)["peak_hour"] == 3

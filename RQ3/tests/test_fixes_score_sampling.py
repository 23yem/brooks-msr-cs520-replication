import pytest

from rq3.sampling import simple_random_sample, standardized_mean_difference, stratified_sample
from rq3.stages.s5_score import aggregate, parse_response
from rq3.stages.s6_fixes import classify_message, reverts_pr


@pytest.mark.parametrize("msg,want", [
    ("fix: handle empty token", "fix"),
    ("Fix crash when cart is empty", "fix"),
    ("fix(deps): bump axios", "fix"),          # conventional fix wins
    ("chore: bump deps to fix audit", "non_defect"),
    ("docs: fix typo in README", "non_defect"),
    ('Revert "Add login"\n\nThis reverts commit abc1234.', "revert"),
    ("Add dark mode", "other"),
])
def test_classify_message(msg, want):
    assert classify_message(msg) == want


def test_revert_matches_pr_by_sha_number_or_title():
    m = 'Revert "Add login (#12)"\n\nThis reverts commit deadbeef12.'
    assert reverts_pr(m, 12, "Add login", set())
    assert reverts_pr(m, 99, "", {"deadbeef1234567"})
    assert not reverts_pr("Revert something else", 12, "Add login", {"cafe123"})


def test_aggregate_majority_and_median():
    assert aggregate([2, 2, 3])["score"] == 2
    assert aggregate([2, 2, 3])["rule"] == "majority"
    r = aggregate([0, 1, 3])
    assert (r["score"], r["rule"], r["spread"]) == (1, "median", 3)


def test_parse_response_tolerates_fences_and_rejects_bad_scores():
    assert parse_response('```json\n{"score": 2, "evidence": ["x"]}\n```')["score"] == 2
    with pytest.raises(ValueError):
        parse_response('{"score": 5}')


def test_stratified_sample_is_deterministic_and_floors_rare_strata():
    items = [(f"c{i}", "common") for i in range(100)] + [("r1", "rare"), ("r2", "rare")]
    s1 = stratified_sample(items, 10, seed=520, min_per_stratum=2)
    s2 = stratified_sample(items, 10, seed=520, min_per_stratum=2)
    assert s1 == s2
    assert sum(r["stratum"] == "rare" for r in s1) == 2
    assert {r["p_incl"] for r in s1 if r["stratum"] == "rare"} == {1.0}


def test_different_seeds_draw_different_samples():
    ids = [str(i) for i in range(1000)]
    assert simple_random_sample(ids, 20, 1) != simple_random_sample(ids, 20, 2)


def test_smd():
    assert standardized_mean_difference([1, 2, 3], [1, 2, 3]) == 0
    assert standardized_mean_difference([10, 11, 12], [1, 2, 3]) > 1


def test_summarize_pr_windows_distinct_and_errors():
    from rq3.stages.s6_fixes import FollowUp, summarize_pr
    rows = [
        FollowUp("a", 3, "fix", True, False, False),
        FollowUp("a", 3, "fix", True, False, False),     # same commit twice -> counted once
        FollowUp("b", 20, "fix", True, True, False),     # inside 30d, not 14d
        FollowUp("c", 60, "fix", True, False, False),    # only 90d
        FollowUp("d", 5, "fix", False, False, False),    # same-file only
        FollowUp("e", 6, "fix", None, False, False),     # SZZ error
        FollowUp("f", 2, "revert", False, False, True),
        FollowUp("g", 1, "other", False, False, False),
    ]
    got = summarize_pr(rows, [14, 30, 90], 30)
    assert got == {"fixes_14d": 1, "fixes_30d": 2, "fixes_90d": 3, "samefile_fixes_30d": 4,
                   "reverts_30d": 1, "n_followups": 7, "szz_errors": 1}

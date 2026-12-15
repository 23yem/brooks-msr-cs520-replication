import math

import pytest

from rq3.stages.s7_compare import categorical_rows, numeric_row


def test_numeric_row_uses_log1p_and_ignores_missing():
    med_i, med_e, miss, smd = numeric_row([1, 3, None], [7, 7], log=True)
    assert (med_i, med_e, miss) == (2, 7, 1)
    # log1p: incl. {ln2, ln4}, excl. {ln8, ln8}. Mean gap 1.5·ln2, pooled SD ln2/2 -> 3.
    assert smd == pytest.approx(3.0)
    assert numeric_row([5, 5], [5, 5], log=False)[3] == 0.0


def test_categorical_rows_pool_rare_levels():
    inc = ["a", "a", "b", "c"]
    exc = ["a", "b", "b", "d"]
    rows = categorical_rows(inc, exc, top=2)
    assert [r[0] for r in rows] == ["a", "b", "(other)"]
    other = rows[-1]
    assert (other[1], other[2]) == (25.0, 25.0)
    assert other[3] == 0.0
    assert rows[0][1:3] == (50.0, 25.0) and rows[0][3] > 0


def test_empty_group_gives_nan_not_a_crash():
    assert math.isnan(numeric_row([1, 2], [], log=True)[3])
    assert math.isnan(categorical_rows(["a"], [], top=0)[0][3])

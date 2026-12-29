import numpy as np
import pandas as pd
import pytest

from analytics import stats as st


def test_required_n_matches_textbook_formula():
    # n = (z_a + z_b)^2 * 2 p (1 - p) / d^2, about 25,600 per arm for 10% -> 10.75%
    assert st.required_n_per_arm(0.10, 0.075) == pytest.approx(25_900, rel=0.03)


def test_mde_and_sample_size_are_inverse():
    n = st.required_n_per_arm(0.6, 0.02)
    assert st.achievable_mde(0.6, n) == pytest.approx(0.012, rel=0.03)


def test_srm_flags_a_broken_split_only():
    assert st.srm_test(50_000, 50_200)[1] > 0.1
    assert st.srm_test(50_000, 52_000)[1] < 0.001


def test_cuped_is_unbiased_and_tighter():
    rng = np.random.default_rng(0)
    raw_diffs, adj_diffs = [], []
    for _ in range(300):
        x = rng.normal(size=2000)
        t = rng.integers(0, 2, 2000)
        y = 1.0 * x + 0.2 * t + rng.normal(size=2000)
        df = pd.DataFrame({"x": x, "y": y, "is_treatment": t})
        adj, reduction = st.cuped(df, "y", ["x"])
        adj_diffs.append(adj.diff)
        raw_diffs.append(st.diff_in_means(y[t == 0], y[t == 1]).diff)
    assert np.mean(adj_diffs) == pytest.approx(0.2, abs=0.01)
    assert np.var(adj_diffs) < 0.65 * np.var(raw_diffs)
    assert reduction == pytest.approx(0.5, abs=0.08)


def test_ratio_metric_error_matches_simulation():
    rng = np.random.default_rng(1)
    diffs, ses = [], []
    for _ in range(400):
        orders = rng.poisson(1.5, (2, 3000)) + 1
        refunds = rng.binomial(orders, 0.05)
        e = st.ratio_metric(refunds[0], orders[0], refunds[1], orders[1])
        diffs.append(e.diff)
        ses.append(e.se)
    assert np.mean(ses) == pytest.approx(np.std(diffs), rel=0.12)


def test_non_inferiority_needs_the_whole_interval():
    e = st.Effect("m", 1, 1, 0.0, 0.1, -0.2, 0.2, 1.0)
    assert not st.non_inferior(e, 0.1)
    assert st.non_inferior(e, 0.3)
    assert not st.non_inferior(e, 0.1, higher_is_worse=False)


def test_holm():
    assert st.holm([0.01, 0.04, 0.03]).tolist() == pytest.approx([0.03, 0.06, 0.06])


def make_panel(effect, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for s in range(27):
        base, users = rng.uniform(0.03, 0.08), int(rng.uniform(2_000, 20_000))
        for w in range(20):
            treated, post = int(s < 9), int(w >= 12)
            rate = base * (1 + 0.2 * np.sin(w / 3)) * (1 + effect * treated * post)
            rows.append(
                (
                    f"S{s:02d}",
                    pd.Timestamp("2026-01-05") + pd.Timedelta(weeks=w),
                    users,
                    float(rng.poisson(users * rate)),
                    treated,
                    post,
                )
            )
    cols = ["state", "week_start", "registered_users", "orders", "is_treated_region", "is_post"]
    p = pd.DataFrame(rows, columns=cols)
    return p.assign(did=(p["is_treated_region"] * p["is_post"]).astype(float))


def test_did_recovers_effect_despite_seasonality():
    r = st.did_poisson(make_panel(0.10))
    assert r["ci_low"] < 0.10 < r["ci_high"]
    assert r["p_value"] < 0.01


def test_did_and_permutation_find_nothing_when_nothing_happened():
    panel = make_panel(0.0, seed=3)
    assert st.did_poisson(panel)["p_value"] > 0.05
    assert st.permutation_p_value(panel, n_perm=40) > 0.05

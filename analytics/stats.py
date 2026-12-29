"""Experiment and causal-inference statistics used by the readout notebook and the tests."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.power import NormalIndPower
from statsmodels.stats.proportion import proportion_effectsize


@dataclass
class Effect:
    """Difference between treatment and control, with a confidence interval."""

    metric: str
    control: float
    treatment: float
    diff: float
    se: float
    ci_low: float
    ci_high: float
    p_value: float

    @property
    def relative(self):
        return self.diff / self.control

    def as_dict(self):
        return {
            **{k: float(v) if k != "metric" else v for k, v in vars(self).items()},
            "relative": float(self.relative),
        }


def _effect(metric, control, treatment, diff, se, alpha=0.05):
    half = stats.norm.ppf(1 - alpha / 2) * se
    p = 2 * stats.norm.sf(abs(diff / se))
    return Effect(metric, control, treatment, diff, se, diff - half, diff + half, p)


# ---- design ------------------------------------------------------------------------------
def required_n_per_arm(baseline, relative_mde, alpha=0.05, power=0.80):
    h = proportion_effectsize(baseline * (1 + relative_mde), baseline)
    return int(np.ceil(NormalIndPower().solve_power(h, alpha=alpha, power=power)))


def achievable_mde(baseline, n_per_arm, alpha=0.05, power=0.80):
    """Smallest absolute lift detectable with this many users per arm."""
    z = stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(power)
    return z * np.sqrt(2 * baseline * (1 - baseline) / n_per_arm)


def srm_test(n_control, n_treatment, expected_share=0.5):
    total = n_control + n_treatment
    expected = [total * (1 - expected_share), total * expected_share]
    res = stats.chisquare([n_control, n_treatment], expected)
    return float(res.statistic), float(res.pvalue)


# ---- A/B estimators ----------------------------------------------------------------------
def diff_in_means(control, treatment, metric="metric"):
    """Large-sample difference in means with unequal variances. Covers binary metrics too."""
    c, t = np.asarray(control, float), np.asarray(treatment, float)
    se = np.sqrt(c.var(ddof=1) / c.size + t.var(ddof=1) / t.size)
    return _effect(metric, c.mean(), t.mean(), t.mean() - c.mean(), se)


def ratio_metric(num_c, den_c, num_t, den_t, metric="ratio"):
    """Difference in ratio-of-sums (for example refunds per order) with delta-method errors.

    Users are the randomised unit but orders are the denominator, so treating orders as
    independent would understate the variance.
    """

    def ratio(num, den):
        num, den = np.asarray(num, float), np.asarray(den, float)
        r = num.sum() / den.sum()
        return r, (num - r * den).var(ddof=1) / (num.size * den.mean() ** 2)

    (rc, vc), (rt, vt) = ratio(num_c, den_c), ratio(num_t, den_t)
    return _effect(metric, rc, rt, rt - rc, np.sqrt(vc + vt))


def cuped(df, outcome, covariates, treat="is_treatment", metric=None):
    """CUPED with one or more pre-exposure covariates.

    theta is fitted on pooled, arm-centred data, and the adjusted outcome is
    y - (x - mean(x)) @ theta. Returns the effect and the share of variance removed.
    """
    y = df[outcome].to_numpy(float)
    x = df[covariates].to_numpy(float)
    arm = df[treat].to_numpy()
    yc, xc = y.copy(), x.copy()
    for a in (0, 1):
        yc[arm == a] -= y[arm == a].mean()
        xc[arm == a] -= x[arm == a].mean(axis=0)
    theta = np.linalg.lstsq(xc, yc, rcond=None)[0]
    adjusted = y - (x - x.mean(axis=0)) @ theta
    effect = diff_in_means(adjusted[arm == 0], adjusted[arm == 1], metric or outcome)
    raw = diff_in_means(y[arm == 0], y[arm == 1])
    return effect, 1 - (effect.se / raw.se) ** 2


def non_inferior(effect: Effect, margin, higher_is_worse=True):
    """The whole 95% interval must sit on the safe side of the pre-agreed margin."""
    return effect.ci_high < margin if higher_is_worse else effect.ci_low > -margin


def holm(p_values):
    p = np.asarray(p_values, float)
    order = np.argsort(p)
    adjusted = np.maximum.accumulate((p.size - np.arange(p.size)) * p[order])
    out = np.empty_like(p)
    out[order] = np.minimum(adjusted, 1)
    return out


# ---- difference-in-differences -----------------------------------------------------------
def _did_design(panel, terms):
    fe = pd.get_dummies(panel[["state", "week_start"]].astype(str), drop_first=True, dtype=float)
    return sm.add_constant(pd.concat([panel[terms], fe], axis=1)).astype(float)


def did_poisson(panel, term="did"):
    """Two-way fixed-effects Poisson regression of orders, offset by registered users.

    A rate model suits this panel: seasonality scales order rates by a percentage rather than by
    a fixed amount, and small states have zero-order weeks that would break a log-OLS model.
    exp(coef) - 1 is the relative lift. Errors are clustered by state with a t(G - 1) reference.
    """
    p = panel.reset_index(drop=True)
    x = _did_design(p, [term])
    groups = p["state"].astype("category").cat.codes.to_numpy()
    fit = sm.GLM(
        p["orders"], x, family=sm.families.Poisson(), offset=np.log(p["registered_users"])
    ).fit(cov_type="cluster", cov_kwds={"groups": groups})
    b, se = fit.params[term], fit.bse[term]
    dof = p["state"].nunique() - 1
    half = stats.t.ppf(0.975, dof) * se
    return {
        "log_effect": float(b),
        "se": float(se),
        "relative_lift": float(np.expm1(b)),
        "ci_low": float(np.expm1(b - half)),
        "ci_high": float(np.expm1(b + half)),
        "p_value": float(2 * stats.t.sf(abs(b / se), dof)),
        "clusters": dof + 1,
    }


def permutation_p_value(panel, n_perm=500, seed=7):
    """Randomisation inference: reassign the perk to random sets of nine states and compare t."""
    rng = np.random.default_rng(seed)
    observed = did_poisson(panel)
    t_obs = abs(observed["log_effect"] / observed["se"])
    states = panel["state"].unique()
    n_treated = panel.loc[panel["is_treated_region"] == 1, "state"].nunique()
    hits = 0
    for _ in range(n_perm):
        fake = rng.choice(states, n_treated, replace=False)
        p = panel.assign(did=(panel["state"].isin(fake) & (panel["is_post"] == 1)).astype(float))
        r = did_poisson(p)
        hits += abs(r["log_effect"] / r["se"]) >= t_obs
    return (hits + 1) / (n_perm + 1)


def event_study(panel, bin_weeks=3):
    """Treated-vs-control gap by period relative to launch, against the last pre-launch period."""
    p = panel.reset_index(drop=True).copy()
    launch = p.loc[p["is_post"] == 1, "week_start"].min()
    p["bin"] = ((p["week_start"] - launch).dt.days // 7) // bin_weeks
    bins = [b for b in sorted(p["bin"].unique()) if b != -1]
    terms = []
    for b in bins:
        name = f"bin_{b}"
        p[name] = ((p["bin"] == b) & (p["is_treated_region"] == 1)).astype(float)
        terms.append(name)
    x = _did_design(p, terms)
    groups = p["state"].astype("category").cat.codes.to_numpy()
    fit = sm.GLM(
        p["orders"], x, family=sm.families.Poisson(), offset=np.log(p["registered_users"])
    ).fit(cov_type="cluster", cov_kwds={"groups": groups})
    crit = stats.t.ppf(0.975, p["state"].nunique() - 1)
    out = pd.DataFrame({"bin": bins, "coef": fit.params[terms].values, "se": fit.bse[terms].values})
    out = pd.concat([out, pd.DataFrame({"bin": [-1], "coef": [0.0], "se": [0.0]})]).sort_values(
        "bin"
    )
    out["ci_low"], out["ci_high"] = out["coef"] - crit * out["se"], out["coef"] + crit * out["se"]
    out["week_from_launch"] = out["bin"] * bin_weeks
    return out.reset_index(drop=True)

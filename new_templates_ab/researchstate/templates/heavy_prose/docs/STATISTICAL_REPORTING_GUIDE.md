# Statistical Reporting Guide (ResearchState Legacy Documentation)

## Uncertainty and Sample Sizes

Point estimates without sample size `n` and uncertainty intervals (`ci_low`, `ci_high`) are incomplete. Always verify that `ci_low <= point_estimate <= ci_high` and that `n` matches the artifact's recorded observation count.

## Paired Case-Level Regressions

Aggregate pass rates hide churn when a candidate fixes one test case while breaking another. Always run paired case-level diffs, compute exact two-sided McNemar binomial p-values on discordant pairs (`fixed` vs `regressed`), compute Wilson score intervals for proportions, and use paired geometric mean ratios for positive latency or token multipliers.

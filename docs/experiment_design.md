# Experiment design: checkout redesign

**Hypothesis.** A single-page checkout raises the share of users who complete an order.

| Item | Choice |
|---|---|
| Unit and split | User, 50/50 by salted hash of `user_id` |
| Trigger | First `checkout_start` event during enrolment (users who never reach checkout are not counted) |
| Enrolment | 6 April to 10 May 2026, with exposure running to 17 May so everyone gets seven full days |
| Primary metric | Placed an order within 7 days of first exposure |
| Secondary metrics | Subscribed within 7 days; net revenue per user over 7 days (Holm-corrected) |
| Target effect | 2% relative lift, 5% two-sided alpha, 80% power |
| CUPED covariates | Orders, net-of-discount spend and sessions in the 56 days before first exposure, plus a flag for having any history |

## Guardrails

A guardrail passes only if the whole 95% confidence interval is inside its margin.

| Guardrail | Margin |
|---|---|
| Mean checkout latency per user | +5% of control |
| Refunded share of orders (30 days) | +0.5 points |
| Users opening a support ticket (30 days) | +0.5 points |
| Users returning on days 31 to 60 | -1.0 point |

## Decision rule

Ship where the primary metric improves and every guardrail passes. Rollout is controlled by
platform, so results are also read by platform, with an interaction test to check that any
difference is real.

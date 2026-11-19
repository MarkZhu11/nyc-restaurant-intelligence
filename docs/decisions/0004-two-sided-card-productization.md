# ADR 0004: Productize a gated two-sided Trend Card

Status: accepted and deployed, 2026-11-15.

## Decision

Serve a reviewed JSON Trend Card that keeps supply, attention, menu adoption,
search intent, and consumer demand separate. Do not calculate an opportunity
score. Unknown demand forces `market_opportunity_status=insufficient_evidence`
and low business-inference confidence.

Raw facts stay in RLS-enabled backend tables. Published cards live in
`private_market_trends.market_trend_cards`; a `security_invoker=true` view,
`public.market_trend_cards_api`, exposes only published rows. Browser roles have
SELECT only on that view and no access to raw Market Trend tables.

## Why

Current supply and attention signals have different geography and sampling
frames, while demand is absent. A parallel presentation gives useful decision
context without turning one proxy into an unsupported market verdict.

## Deferred

- Real demand data and neighborhood-level Matcha supply classification.
- Longitudinal menu adoption.
- Public dashboard access; the delivered Site remains owner-private.
- A live frontend REST client. No publishable key is configured, so the database
  view is role-tested while the dashboard ships the same reviewed JSON snapshot.

Re-evaluate opportunity stages only after comparable history plus an independent
demand signal meet documented sample thresholds.

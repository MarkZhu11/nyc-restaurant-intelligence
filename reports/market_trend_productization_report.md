# Market Trend productization report

Date: 2026-11-15

## Verified vertical slice

`Dining Out snapshot + RSS/menu evidence → normalized observations → metrics →
evidence/confidence gate → two-sided Trend Card → private Supabase serving view →
read-only API/static dashboard`.

Remote publication to project `imxisobtuataudxfpuyf` completed with 6 source
documents, 2,535 observations, 110 trend snapshots, 110 evidence links, and one
reviewed card. An identical second publication returned `already_published=true`.
Migration history is aligned through
`20261116013202_index_market_trend_load_marker_card`.

## Security verification

- private card table RLS: enabled;
- serving view: `security_invoker=true`;
- `anon` SELECT: allowed;
- `anon` INSERT/UPDATE/DELETE: denied;
- `anon` raw Market Trend access: denied;
- unknown-demand gate: passed.

The first audit caught Supabase's broad automatic grants on the newly created
view. A forward migration revoked them and re-granted SELECT only; all final
individual privilege checks passed.

## Delivered product

Owner-private dashboard:
`https://nyc-restaurant-market-context.exoticskink4.chatgpt.site`

The UI shows readiness, separate signal panels, decomposed confidence,
next-investigation actions, limitations, and six evidence links. It does not call
attention demand and does not issue an opening recommendation.

## Prototype boundaries

Attention counts use non-stationary rolling feeds. Menu pages have one snapshot.
NTA supply covers all Dining Out licenses and is not Matcha-specific. Consumer
demand is unknown. The deployed static dashboard contains the reviewed card
snapshot; a live REST client awaits a configured publishable key.

# ADR 0005: Live weekly multi-trend serving

Status: accepted and deployed, 2026-11-16.

## Decision

Use a config-driven weekly registry and immutable run/card history. Keep the
dashboard as a cacheable static shell, but load catalog, latest, history, and
evidence from Supabase REST with a publishable key.

Use deterministic rules for stable extraction. Permit an optional controlled
open-source model only for ambiguous event semantics and require a verbatim
supporting span. Model unavailability cannot stop rule processing.

## Consequences

A new weekly publication appears in the dashboard without rebuilding the Site.
Three trends share one pipeline and schema. The system can display a zero-event
week without inventing momentum. Twelve comparable completed snapshots are
required before persistence is eligible.

The scheduler is versioned as GitHub Actions rather than Supabase Edge Functions
because Python extraction and optional local-model inference exceed the intended
Edge runtime. Activation still requires the workflow to reach the default branch
and a configured database secret.


-- Minimal evidence and market-signal schema for the Market Trend MVP.
-- Backend-only by default: every table has RLS and no client-role grants.

create table if not exists public.source_documents (
    document_id text primary key,
    source_name text not null,
    source_type text not null,
    title text not null,
    url text not null,
    published_at timestamptz,
    fetched_at timestamptz not null,
    content_hash text not null,
    summary text,
    reliability_tier text not null,
    dataset_id text,
    constraint source_documents_id_hash check (length(document_id) = 64),
    constraint source_documents_content_hash check (length(content_hash) = 64),
    constraint source_documents_url_nonempty check (length(trim(url)) > 0),
    constraint source_documents_type check (
        source_type in (
            'official_dataset_snapshot',
            'official_rss',
            'official_webpage',
            'news_article',
            'restaurant_webpage'
        )
    ),
    constraint source_documents_reliability check (
        reliability_tier in ('A_official', 'B_primary', 'C_secondary', 'D_unverified')
    ),
    constraint source_documents_content_unique unique (url, content_hash)
);

create table if not exists public.market_signal_observations (
    observation_id text primary key,
    signal_type text not null,
    entity_type text not null,
    entity_key text not null,
    entity_name text,
    restaurant_snapshot_id text,
    restaurant_camis text,
    cuisine text,
    dish text,
    policy_topic text,
    enrichment_id text not null,
    geography_type text not null,
    geography_id text not null,
    observed_at timestamptz not null,
    signal_value double precision not null,
    source_document_id text not null,
    extraction_method text not null,
    extraction_confidence double precision not null,
    entity_match_confidence double precision not null,
    supporting_evidence_span jsonb not null,
    constraint market_signal_observations_id_hash check (length(observation_id) = 64),
    constraint market_signal_observations_source_fkey
        foreign key (source_document_id)
        references public.source_documents (document_id),
    constraint market_signal_observations_restaurant_fkey
        foreign key (restaurant_snapshot_id, restaurant_camis)
        references public.restaurants (snapshot_id, camis),
    constraint market_signal_observations_nta_fkey
        foreign key (enrichment_id, geography_id)
        references public.ref_nta2020 (enrichment_id, nta_code),
    constraint market_signal_observations_restaurant_pair check (
        (restaurant_snapshot_id is null and restaurant_camis is null)
        or (restaurant_snapshot_id is not null and restaurant_camis is not null)
    ),
    constraint market_signal_observations_confidence check (
        extraction_confidence between 0 and 1
        and entity_match_confidence between 0 and 1
    ),
    constraint market_signal_observations_geography check (
        geography_type = 'NTA2020'
    )
);

create table if not exists public.trend_snapshots (
    snapshot_id text primary key,
    run_id text not null,
    entity_type text not null,
    entity_key text not null,
    entity_name text,
    geography_type text not null,
    geography_id text not null,
    enrichment_id text not null,
    period_start date not null,
    period_end date not null,
    window_days integer not null,
    baseline_start date not null,
    baseline_end date not null,
    current_value double precision not null,
    baseline_value double precision,
    growth double precision,
    acceleration double precision,
    persistence double precision,
    source_diversity integer not null,
    geographic_spread double precision,
    demand_momentum double precision,
    supply_momentum double precision,
    competition_pressure double precision,
    confidence double precision not null,
    trend_stage text not null,
    insufficient_reason text,
    robust_z_score double precision,
    robust_z_reason text,
    statistical_anomaly boolean not null,
    methodology jsonb not null,
    constraint trend_snapshots_id_hash check (length(snapshot_id) = 64),
    constraint trend_snapshots_run_hash check (length(run_id) = 64),
    constraint trend_snapshots_nta_fkey
        foreign key (enrichment_id, geography_id)
        references public.ref_nta2020 (enrichment_id, nta_code),
    constraint trend_snapshots_period check (
        period_start <= period_end
        and baseline_start <= baseline_end
        and baseline_end < period_start
        and window_days > 0
    ),
    constraint trend_snapshots_bounds check (
        persistence between 0 and 1
        and source_diversity >= 0
        and (geographic_spread is null or geographic_spread between 0 and 1)
        and (demand_momentum is null or demand_momentum between -1 and 1)
        and (supply_momentum is null or supply_momentum between -1 and 1)
        and (competition_pressure is null or competition_pressure between 0 and 1)
        and confidence between 0 and 1
    ),
    constraint trend_snapshots_stage check (
        trend_stage in (
            'emerging',
            'accelerating',
            'established',
            'saturating',
            'declining',
            'insufficient_history',
            'insufficient_evidence'
        )
    )
);

create table if not exists public.trend_snapshot_evidence (
    snapshot_id text not null,
    document_id text not null,
    supporting_observation_count integer not null,
    constraint trend_snapshot_evidence_pkey primary key (snapshot_id, document_id),
    constraint trend_snapshot_evidence_snapshot_fkey
        foreign key (snapshot_id)
        references public.trend_snapshots (snapshot_id),
    constraint trend_snapshot_evidence_document_fkey
        foreign key (document_id)
        references public.source_documents (document_id),
    constraint trend_snapshot_evidence_count check (supporting_observation_count >= 0)
);

create index if not exists market_signal_observations_source_idx
    on public.market_signal_observations (source_document_id);
create index if not exists market_signal_observations_restaurant_idx
    on public.market_signal_observations (restaurant_snapshot_id, restaurant_camis);
create index if not exists market_signal_observations_window_idx
    on public.market_signal_observations (
        signal_type,
        geography_type,
        geography_id,
        observed_at
    );
create index if not exists market_signal_observations_nta_idx
    on public.market_signal_observations (enrichment_id, geography_id);
create index if not exists trend_snapshots_nta_period_idx
    on public.trend_snapshots (enrichment_id, geography_id, period_end desc);
create index if not exists trend_snapshot_evidence_document_idx
    on public.trend_snapshot_evidence (document_id);

alter table public.source_documents enable row level security;
alter table public.market_signal_observations enable row level security;
alter table public.trend_snapshots enable row level security;
alter table public.trend_snapshot_evidence enable row level security;

revoke all on table public.source_documents from anon, authenticated;
revoke all on table public.market_signal_observations from anon, authenticated;
revoke all on table public.trend_snapshots from anon, authenticated;
revoke all on table public.trend_snapshot_evidence from anon, authenticated;

comment on table public.source_documents is
    'Minimal source metadata and hashes; raw webpage bodies are not stored here.';
comment on table public.market_signal_observations is
    'Traceable structured observations extracted from source documents.';
comment on table public.trend_snapshots is
    'Windowed, explainable trend metrics; unknown demand remains null.';
comment on table public.trend_snapshot_evidence is
    'Many-to-many evidence links from trend snapshots to source documents.';

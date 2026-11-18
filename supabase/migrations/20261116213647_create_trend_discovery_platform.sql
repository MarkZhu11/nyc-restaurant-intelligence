-- Backend-only Trend Discovery lifecycle and sampling-frame-safe weekly metrics.
set lock_timeout = '5s';
set statement_timeout = '30s';

alter table public.source_documents
    add column if not exists source_id text,
    add column if not exists publisher text,
    add column if not exists source_family text,
    add column if not exists sampling_frame_id text,
    add column if not exists document_cluster_id text,
    add column if not exists discovery_eligible boolean,
    add column if not exists restaurant_relevance_confidence double precision,
    add column if not exists geography_match_confidence double precision;

alter table public.source_documents
    drop constraint if exists source_documents_discovery_confidence;
alter table public.source_documents
    add constraint source_documents_discovery_confidence check (
        (restaurant_relevance_confidence is null
            or restaurant_relevance_confidence between 0 and 1)
        and (geography_match_confidence is null
            or geography_match_confidence between 0 and 1)
    );

create index if not exists source_documents_discovery_frame_idx
    on public.source_documents (sampling_frame_id, published_at desc)
    where discovery_eligible;
create index if not exists source_documents_document_cluster_idx
    on public.source_documents (document_cluster_id)
    where document_cluster_id is not null;

create table if not exists private_market_trends.discovery_source_runs (
    run_id text primary key,
    source_snapshot_id text not null,
    week_start date not null,
    week_end date not null,
    sampling_frame_id text not null,
    sampling_frame_hash text not null,
    sampling_completeness double precision not null,
    expected_source_count integer not null,
    successful_source_count integer not null,
    source_status jsonb not null,
    document_count integer not null,
    eligible_document_count integer not null,
    run_manifest_hash text not null,
    created_at timestamptz not null default now(),
    constraint discovery_source_runs_id check (length(run_id) = 64),
    constraint discovery_source_runs_frame_hash check (length(sampling_frame_hash) = 64),
    constraint discovery_source_runs_manifest_hash check (length(run_manifest_hash) = 64),
    constraint discovery_source_runs_week check (
        week_end = week_start + 6 and extract(isodow from week_start) = 1
    ),
    constraint discovery_source_runs_completeness check (
        sampling_completeness between 0 and 1
        and successful_source_count between 0 and expected_source_count
    ),
    constraint discovery_source_runs_counts check (
        document_count >= 0
        and eligible_document_count between 0 and document_count
    ),
    constraint discovery_source_runs_source_status check (jsonb_typeof(source_status) = 'array')
);

create table if not exists private_market_trends.candidate_topics (
    candidate_id text primary key,
    canonical_label text not null,
    normalized_label text not null,
    candidate_type text not null,
    status text not null,
    first_seen_at timestamptz not null,
    last_seen_at timestamptz not null,
    review_status text not null default 'pending',
    promoted_trend_id text,
    merged_into_candidate_id text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint candidate_topics_type check (
        candidate_type in (
            'cuisine', 'dish_beverage', 'business_format', 'menu_pricing',
            'business_event', 'policy_cost'
        )
    ),
    constraint candidate_topics_status check (
        status in (
            'new_candidate', 'watching', 'emerging_candidate',
            'validated_attention_trend', 'monitored_topic', 'rejected',
            'merged', 'expired', 'insufficient_history', 'sampling_frame_changed'
        )
    ),
    constraint candidate_topics_review check (
        review_status in ('pending', 'accepted', 'rejected', 'merged', 'needs_review')
    ),
    constraint candidate_topics_dates check (first_seen_at <= last_seen_at),
    constraint candidate_topics_promoted_fkey
        foreign key (promoted_trend_id)
        references private_market_trends.trend_definitions (trend_id),
    constraint candidate_topics_merged_fkey
        foreign key (merged_into_candidate_id)
        references private_market_trends.candidate_topics (candidate_id),
    constraint candidate_topics_merge_state check (
        (status = 'merged' and merged_into_candidate_id is not null)
        or (status <> 'merged' and merged_into_candidate_id is null)
    ),
    constraint candidate_topics_promoted_state check (
        status <> 'monitored_topic' or promoted_trend_id is not null
    ),
    constraint candidate_topics_normalized_unique unique (candidate_type, normalized_label)
);

create table if not exists private_market_trends.candidate_topic_aliases (
    candidate_id text not null,
    alias text not null,
    normalized_alias text not null,
    match_method text not null,
    confidence double precision not null,
    created_at timestamptz not null default now(),
    constraint candidate_topic_aliases_pkey primary key (candidate_id, normalized_alias),
    constraint candidate_topic_aliases_candidate_fkey
        foreign key (candidate_id)
        references private_market_trends.candidate_topics (candidate_id),
    constraint candidate_topic_aliases_confidence check (confidence between 0 and 1)
);

create table if not exists private_market_trends.document_candidate_mentions (
    mention_id text primary key,
    document_id text not null,
    candidate_id text not null,
    evidence_span text not null,
    extraction_method text not null,
    confidence double precision not null,
    created_at timestamptz not null default now(),
    constraint document_candidate_mentions_id check (length(mention_id) = 64),
    constraint document_candidate_mentions_document_fkey
        foreign key (document_id) references public.source_documents (document_id),
    constraint document_candidate_mentions_candidate_fkey
        foreign key (candidate_id)
        references private_market_trends.candidate_topics (candidate_id),
    constraint document_candidate_mentions_confidence check (confidence between 0 and 1),
    constraint document_candidate_mentions_span check (length(trim(evidence_span)) > 0),
    constraint document_candidate_mentions_unique unique (document_id, candidate_id)
);

create table if not exists private_market_trends.business_event_clusters (
    event_cluster_id text primary key,
    event_type text not null,
    entity text,
    geography text not null,
    event_date date,
    document_count integer not null,
    unique_publisher_count integer not null,
    source_family_count integer not null,
    created_at timestamptz not null default now(),
    constraint business_event_clusters_id check (length(event_cluster_id) = 64),
    constraint business_event_clusters_counts check (
        document_count > 0
        and unique_publisher_count > 0
        and source_family_count > 0
    )
);

create table if not exists private_market_trends.business_event_cluster_documents (
    event_cluster_id text not null,
    document_id text not null,
    constraint business_event_cluster_documents_pkey
        primary key (event_cluster_id, document_id),
    constraint business_event_cluster_documents_event_fkey
        foreign key (event_cluster_id)
        references private_market_trends.business_event_clusters (event_cluster_id),
    constraint business_event_cluster_documents_document_fkey
        foreign key (document_id) references public.source_documents (document_id)
);

create table if not exists private_market_trends.candidate_weekly_metrics (
    metric_id text primary key,
    candidate_id text not null,
    week_start date not null,
    week_end date not null,
    sampling_frame_id text not null,
    sampling_frame_hash text not null,
    mention_count integer not null,
    unique_document_count integer not null,
    unique_event_count integer not null,
    unique_publisher_count integer not null,
    source_family_count integer not null,
    geographic_spread integer not null,
    menu_adoption_count integer,
    supply_event_count integer,
    duplicate_concentration double precision not null,
    sampling_completeness double precision not null,
    discovery_score double precision not null,
    source_snapshot_id text not null,
    document_ids jsonb not null,
    event_cluster_ids jsonb not null,
    created_at timestamptz not null default now(),
    constraint candidate_weekly_metrics_id check (length(metric_id) = 64),
    constraint candidate_weekly_metrics_candidate_fkey
        foreign key (candidate_id)
        references private_market_trends.candidate_topics (candidate_id),
    constraint candidate_weekly_metrics_week check (
        week_end = week_start + 6 and extract(isodow from week_start) = 1
    ),
    constraint candidate_weekly_metrics_hash check (length(sampling_frame_hash) = 64),
    constraint candidate_weekly_metrics_counts check (
        mention_count >= 0
        and unique_document_count >= 0
        and unique_event_count >= 0
        and unique_event_count <= unique_document_count
        and unique_publisher_count >= 0
        and source_family_count >= 0
        and geographic_spread >= 0
        and (menu_adoption_count is null or menu_adoption_count >= 0)
        and (supply_event_count is null or supply_event_count >= 0)
    ),
    constraint candidate_weekly_metrics_bounds check (
        duplicate_concentration between 0 and 1
        and sampling_completeness between 0 and 1
        and discovery_score between 0 and 100
    ),
    constraint candidate_weekly_metrics_arrays check (
        jsonb_typeof(document_ids) = 'array'
        and jsonb_typeof(event_cluster_ids) = 'array'
    ),
    constraint candidate_weekly_metrics_unique
        unique (candidate_id, week_start, sampling_frame_id, sampling_frame_hash)
);

create table if not exists private_market_trends.trend_evaluations (
    evaluation_id text primary key,
    candidate_id text not null,
    evaluated_at timestamptz not null default now(),
    evaluated_week_start date not null,
    sampling_frame_id text not null,
    sampling_frame_hash text not null,
    trend_status text not null,
    growth double precision,
    acceleration double precision,
    persistence double precision,
    discovery_score double precision not null,
    trend_confidence double precision not null,
    failure_reasons jsonb not null,
    evaluation_json jsonb not null,
    constraint trend_evaluations_id check (length(evaluation_id) = 64),
    constraint trend_evaluations_candidate_fkey
        foreign key (candidate_id)
        references private_market_trends.candidate_topics (candidate_id),
    constraint trend_evaluations_hash check (length(sampling_frame_hash) = 64),
    constraint trend_evaluations_status check (
        trend_status in (
            'new_candidate', 'watching', 'emerging_candidate',
            'validated_attention_trend', 'monitored_topic', 'insufficient_history',
            'sampling_frame_changed'
        )
    ),
    constraint trend_evaluations_bounds check (
        (persistence is null or persistence between 0 and 1)
        and discovery_score between 0 and 100
        and trend_confidence between 0 and 1
    ),
    constraint trend_evaluations_failure_array check (jsonb_typeof(failure_reasons) = 'array'),
    constraint trend_evaluations_unique
        unique (candidate_id, evaluated_week_start, sampling_frame_id, sampling_frame_hash)
);

create table if not exists private_market_trends.discovery_candidate_cards (
    candidate_card_id text primary key,
    candidate_id text not null,
    canonical_label text not null,
    candidate_type text not null,
    week_start date not null,
    week_end date not null,
    lifecycle_status text not null,
    discovery_score double precision not null,
    trend_confidence double precision not null,
    sampling_frame_id text not null,
    sampling_frame_hash text not null,
    source_snapshot_id text not null,
    card_json jsonb not null,
    content_hash text not null,
    published_at timestamptz not null default now(),
    constraint discovery_candidate_cards_id check (length(candidate_card_id) = 64),
    constraint discovery_candidate_cards_candidate_fkey
        foreign key (candidate_id)
        references private_market_trends.candidate_topics (candidate_id),
    constraint discovery_candidate_cards_type check (
        candidate_type in (
            'cuisine', 'dish_beverage', 'business_format', 'menu_pricing',
            'business_event', 'policy_cost'
        )
    ),
    constraint discovery_candidate_cards_status check (
        lifecycle_status in (
            'new_candidate', 'watching', 'emerging_candidate',
            'validated_attention_trend', 'monitored_topic', 'insufficient_history',
            'sampling_frame_changed'
        )
    ),
    constraint discovery_candidate_cards_week check (
        week_end = week_start + 6 and extract(isodow from week_start) = 1
    ),
    constraint discovery_candidate_cards_hashes check (
        length(sampling_frame_hash) = 64 and length(content_hash) = 64
    ),
    constraint discovery_candidate_cards_bounds check (
        discovery_score between 0 and 100 and trend_confidence between 0 and 1
    ),
    constraint discovery_candidate_cards_unique
        unique (candidate_id, week_start, sampling_frame_id, sampling_frame_hash)
);

create table if not exists private_market_trends.trend_promotion_log (
    promotion_id bigint generated always as identity primary key,
    candidate_id text not null,
    previous_status text not null,
    new_status text not null,
    reason text not null,
    reviewed_by text not null,
    reviewed_at timestamptz not null default now(),
    metadata jsonb not null default '{}'::jsonb,
    constraint trend_promotion_log_candidate_fkey
        foreign key (candidate_id)
        references private_market_trends.candidate_topics (candidate_id),
    constraint trend_promotion_log_reason check (length(trim(reason)) > 0),
    constraint trend_promotion_log_reviewer check (length(trim(reviewed_by)) > 0)
);

create index if not exists candidate_topics_review_queue_idx
    on private_market_trends.candidate_topics (review_status, status, last_seen_at desc);
create index if not exists document_candidate_mentions_candidate_idx
    on private_market_trends.document_candidate_mentions (candidate_id, created_at desc);
create index if not exists business_event_cluster_documents_document_idx
    on private_market_trends.business_event_cluster_documents (document_id);
create index if not exists candidate_weekly_metrics_history_idx
    on private_market_trends.candidate_weekly_metrics (
        candidate_id, sampling_frame_id, sampling_frame_hash, week_start desc
    );
create index if not exists trend_evaluations_candidate_idx
    on private_market_trends.trend_evaluations (candidate_id, evaluated_week_start desc);
create index if not exists discovery_candidate_cards_latest_idx
    on private_market_trends.discovery_candidate_cards (
        lifecycle_status, week_end desc, discovery_score desc
    );
create index if not exists trend_promotion_log_candidate_idx
    on private_market_trends.trend_promotion_log (candidate_id, reviewed_at desc);

insert into private_market_trends.candidate_topics (
    candidate_id, canonical_label, normalized_label, candidate_type, status,
    first_seen_at, last_seen_at, review_status, promoted_trend_id
) values
    (
        'matcha_cafe', 'Matcha cafés', 'matcha cafes', 'dish_beverage',
        'monitored_topic', now(), now(), 'accepted', 'matcha_cafe'
    ),
    (
        'omakase', 'Omakase', 'omakase', 'business_format',
        'monitored_topic', now(), now(), 'accepted', 'omakase'
    ),
    (
        'korean_fried_chicken', 'Korean fried chicken', 'korean fried chicken',
        'dish_beverage', 'monitored_topic', now(), now(), 'accepted',
        'korean_fried_chicken'
    )
on conflict (candidate_id) do update set
    canonical_label = excluded.canonical_label,
    normalized_label = excluded.normalized_label,
    candidate_type = excluded.candidate_type,
    status = excluded.status,
    review_status = excluded.review_status,
    promoted_trend_id = excluded.promoted_trend_id,
    last_seen_at = greatest(private_market_trends.candidate_topics.last_seen_at, excluded.last_seen_at),
    updated_at = now();

do $$
declare
    table_name text;
begin
    foreach table_name in array array[
        'discovery_source_runs',
        'candidate_topics',
        'candidate_topic_aliases',
        'document_candidate_mentions',
        'business_event_clusters',
        'business_event_cluster_documents',
        'candidate_weekly_metrics',
        'trend_evaluations',
        'discovery_candidate_cards',
        'trend_promotion_log'
    ] loop
        execute format(
            'alter table private_market_trends.%I enable row level security', table_name
        );
        execute format(
            'revoke all on table private_market_trends.%I from public, anon, authenticated',
            table_name
        );
    end loop;
end
$$;

revoke all on sequence private_market_trends.trend_promotion_log_promotion_id_seq
    from public, anon, authenticated;

comment on table private_market_trends.candidate_topics is
    'Human-reviewed lifecycle registry for automatically discovered and monitored topics.';
comment on table private_market_trends.candidate_weekly_metrics is
    'Sampling-frame-specific weekly candidate metrics; Discovery Score is ranking only.';
comment on table private_market_trends.trend_evaluations is
    'Cross-week validation output with Trend Confidence kept separate from Discovery Score.';
comment on table private_market_trends.discovery_candidate_cards is
    'Reviewed serving projection for discovery candidates; raw discovery tables remain private.';

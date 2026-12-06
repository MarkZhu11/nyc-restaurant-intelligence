-- Trending news store: the headlines behind the Market Trends page, kept in Supabase so
-- signed-in users can download them.
--
-- * One row per article (deduplicated by normalized title, the same key the Discover tab uses).
-- * Written only by the daily Market trend board workflow through ingest_trend_news()
--   with the service_role key. The RPC merges topic tags and deletes rows older than the
--   retention window (default 90 days, a rolling 3 months), so the table stays a few MB.
-- * Readable only by the `authenticated` role (Supabase Auth users). anon gets nothing.
-- * Stores title, publisher, link and date only: no article text.

create table if not exists public.trend_news_articles (
    article_id text primary key,
    title text not null,
    publisher text not null default '',
    url text not null,
    published_at timestamptz not null,
    source_feed text,
    discover_topics text[] not null default '{}',
    watch_topics text[] not null default '{}',
    first_seen_run text not null,
    last_seen_run text not null,
    first_seen_at timestamptz not null default now(),
    last_seen_at timestamptz not null default now(),
    constraint trend_news_articles_id_format check (article_id ~ '^[0-9a-f]{64}$'),
    constraint trend_news_articles_title_nonempty check (length(trim(title)) > 0),
    constraint trend_news_articles_url_http check (url ~* '^https?://')
);

create index if not exists trend_news_articles_published_idx
    on public.trend_news_articles (published_at desc);

comment on table public.trend_news_articles is
    'Headlines (title, publisher, link, date) behind the Market Trends page. Written daily by '
    'the market-trend-board workflow via ingest_trend_news(); readable by signed-in users only.';
comment on column public.trend_news_articles.discover_topics is
    'Discover-tab topic names this headline was counted for (union over all runs).';
comment on column public.trend_news_articles.watch_topics is
    'Watchlist topic ids whose news search returned this headline (union over all runs).';

alter table public.trend_news_articles enable row level security;
revoke all on table public.trend_news_articles from public, anon, authenticated;
grant select on table public.trend_news_articles to authenticated;
grant all on table public.trend_news_articles to service_role;

drop policy if exists "Signed-in users read trend news" on public.trend_news_articles;
create policy "Signed-in users read trend news"
    on public.trend_news_articles
    for select
    to authenticated
    using (true);

-- Upsert one run's headlines, merge topic tags, prune old rows. service_role only.
create or replace function public.ingest_trend_news(
    p_run_id text,
    p_rows jsonb,
    p_keep_days integer default 90
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
    v_inserted integer := 0;
    v_updated integer := 0;
    v_pruned integer := 0;
begin
    if p_run_id is null or length(trim(p_run_id)) = 0 then
        raise exception 'p_run_id is required';
    end if;
    if jsonb_typeof(p_rows) is distinct from 'array' then
        raise exception 'p_rows must be a JSON array';
    end if;
    if p_keep_days is null or p_keep_days < 14 then
        raise exception 'p_keep_days must be at least 14';
    end if;

    with incoming as (
        select distinct on (r.article_id)
            r.article_id,
            r.title,
            coalesce(r.publisher, '') as publisher,
            r.url,
            r.published_at,
            r.source_feed,
            coalesce(r.discover_topics, '{}') as discover_topics,
            coalesce(r.watch_topics, '{}') as watch_topics
        from jsonb_to_recordset(p_rows) as r(
            article_id text,
            title text,
            publisher text,
            url text,
            published_at timestamptz,
            source_feed text,
            discover_topics text[],
            watch_topics text[]
        )
        order by r.article_id
    ),
    upserted as (
        insert into public.trend_news_articles as t (
            article_id, title, publisher, url, published_at, source_feed,
            discover_topics, watch_topics, first_seen_run, last_seen_run
        )
        select
            article_id, title, publisher, url, published_at, source_feed,
            discover_topics, watch_topics, p_run_id, p_run_id
        from incoming
        on conflict (article_id) do update set
            url = excluded.url,
            publisher = case when excluded.publisher <> '' then excluded.publisher else t.publisher end,
            discover_topics = array(
                select distinct tag from unnest(t.discover_topics || excluded.discover_topics) tag
                order by tag
            ),
            watch_topics = array(
                select distinct tag from unnest(t.watch_topics || excluded.watch_topics) tag
                order by tag
            ),
            last_seen_run = excluded.last_seen_run,
            last_seen_at = now()
        returning (xmax = 0) as inserted
    )
    select
        count(*) filter (where inserted),
        count(*) filter (where not inserted)
    into v_inserted, v_updated
    from upserted;

    delete from public.trend_news_articles
    where published_at < now() - make_interval(days => p_keep_days);
    get diagnostics v_pruned = row_count;

    return jsonb_build_object(
        'run_id', p_run_id,
        'inserted', v_inserted,
        'updated', v_updated,
        'pruned', v_pruned,
        'total', (select count(*) from public.trend_news_articles)
    );
end;
$$;

revoke all on function public.ingest_trend_news(text, jsonb, integer) from public, anon, authenticated;
grant execute on function public.ingest_trend_news(text, jsonb, integer) to service_role;

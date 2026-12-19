-- Study Hub — Supabase persistent user progress schema with hardened Row Level Security (RLS)
-- Applied to project `study-hub` (`linlbixfpzwlctrmekcf`) via migration `create_user_progress_table_and_rls`.

create table if not exists public.user_progress (
  user_id uuid primary key references auth.users(id) on delete cascade,
  email text,
  progress_data jsonb not null default '{}'::jsonb,
  custom_decks jsonb not null default '[]'::jsonb,
  updated_at timestamptz not null default now()
);

alter table public.user_progress enable row level security;

revoke all on table public.user_progress from anon;
grant select, insert, update on table public.user_progress to authenticated;

drop policy if exists "Kullanicilar sadece kendi verisini gorebilir" on public.user_progress;
create policy "Kullanicilar sadece kendi verisini gorebilir"
on public.user_progress
for select
to authenticated
using ((select auth.uid()) = user_id);

drop policy if exists "Kullanicilar kendi verisini ekleyebilir" on public.user_progress;
create policy "Kullanicilar kendi verisini ekleyebilir"
on public.user_progress
for insert
to authenticated
with check ((select auth.uid()) = user_id);

drop policy if exists "Kullanicilar kendi verisini guncelleyebilir" on public.user_progress;
create policy "Kullanicilar kendi verisini guncelleyebilir"
on public.user_progress
for update
to authenticated
using ((select auth.uid()) = user_id)
with check ((select auth.uid()) = user_id);

-- ----------------------------------------------------------------------
-- Study Hub — SM-2 per-card spaced repetition table (`public.user_card_progress`)
-- Applied to project `study-hub` (`linlbixfpzwlctrmekcf`) via migration `create_user_card_progress_table_and_rls`.
-- ----------------------------------------------------------------------

create table if not exists public.user_card_progress (
  user_id uuid not null references auth.users(id) on delete cascade,
  namespace text not null default 'vocab.en',
  card_id text not null,
  ease_factor double precision not null default 2.5 check (ease_factor >= 1.3 and ease_factor <= 3.5),
  interval_days double precision not null default 0 check (interval_days >= 0),
  repetitions integer not null default 0 check (repetitions >= 0),
  next_review_date timestamptz not null default now(),
  lapses integer not null default 0 check (lapses >= 0),
  consecutive_again integer not null default 0 check (consecutive_again >= 0),
  is_leech boolean not null default false,
  status text not null default 'new' check (status in ('new', 'learning', 'reviewing', 'mastered')),
  mnemonic text not null default '',
  last_rating text,
  last_reviewed_at timestamptz,
  updated_at timestamptz not null default now(),
  primary key (user_id, namespace, card_id)
);

create index if not exists user_card_progress_due_idx
  on public.user_card_progress (user_id, namespace, next_review_date);

create index if not exists user_card_progress_leech_idx
  on public.user_card_progress (user_id, namespace)
  where is_leech = true;

alter table public.user_card_progress enable row level security;

revoke all on table public.user_card_progress from anon;
grant select, insert, update, delete on table public.user_card_progress to authenticated;

drop policy if exists "Kullanicilar kendi kart ilerlemesini gorebilir" on public.user_card_progress;
create policy "Kullanicilar kendi kart ilerlemesini gorebilir"
on public.user_card_progress
for select
to authenticated
using ((select auth.uid()) = user_id);

drop policy if exists "Kullanicilar kendi kart ilerlemesini ekleyebilir" on public.user_card_progress;
create policy "Kullanicilar kendi kart ilerlemesini ekleyebilir"
on public.user_card_progress
for insert
to authenticated
with check ((select auth.uid()) = user_id);

drop policy if exists "Kullanicilar kendi kart ilerlemesini guncelleyebilir" on public.user_card_progress;
create policy "Kullanicilar kendi kart ilerlemesini guncelleyebilir"
on public.user_card_progress
for update
to authenticated
using ((select auth.uid()) = user_id)
with check ((select auth.uid()) = user_id);

drop policy if exists "Kullanicilar kendi kart ilerlemesini silebilir" on public.user_card_progress;
create policy "Kullanicilar kendi kart ilerlemesini silebilir"
on public.user_card_progress
for delete
to authenticated
using ((select auth.uid()) = user_id);

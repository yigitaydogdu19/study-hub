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

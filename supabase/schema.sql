-- Study Hub — Supabase persistent user progress schema with Row Level Security (RLS)
-- Run this once in Supabase Dashboard -> SQL Editor.

create table if not exists public.user_progress (
  user_id uuid primary key references auth.users(id) on delete cascade,
  email text,
  progress_data jsonb not null default '{}'::jsonb,
  custom_decks jsonb not null default '[]'::jsonb,
  updated_at timestamptz not null default now()
);

alter table public.user_progress enable row level security;

create policy "Kullanicilar sadece kendi verisini gorebilir"
on public.user_progress for select
using (auth.uid() = user_id);

create policy "Kullanicilar kendi verisini ekleyebilir"
on public.user_progress for insert
with check (auth.uid() = user_id);

create policy "Kullanicilar kendi verisini guncelleyebilir"
on public.user_progress for update
using (auth.uid() = user_id);

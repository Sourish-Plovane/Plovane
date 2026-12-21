-- Lock the beta data to signed-in admins, and switch on the unsubscribe list.
--
-- Run once in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.
-- Safe to run again. Needs admins.sql applied first (it defines public.is_admin()).
--
-- Why: admins.sql opened beta_applications to the anon role ("using (true)"), and
-- the anon (publishable) key is public in supabase-config.js. Anyone could read
-- every application (names, emails, projects) and change statuses. It also let
-- any signed-in user, including anonymous sign-ins, read the admins table and
-- its password hashes. After this script:
--   * the website can still only INSERT applications and unsubscribes;
--   * only a signed-in admin (Supabase Auth user whose email is in public.admins)
--     can read applications, change a status, and read the unsubscribe list;
--   * nobody but the service_role can read public.admins.
--
-- Each admin needs a real Supabase Auth login: Authentication -> Users ->
-- Add user (their email + a password, Auto Confirm), with the same email in
-- public.admins.

-- --------------------------------------------------------------------
-- beta_applications: insert-only for the public, read/update for admins
-- --------------------------------------------------------------------
revoke select, update on public.beta_applications from anon;
revoke select, update on public.beta_applications from authenticated;
grant select on public.beta_applications to authenticated;
grant update (status) on public.beta_applications to authenticated;

drop policy if exists "Admins can read applications" on public.beta_applications;
create policy "Admins can read applications"
    on public.beta_applications
    for select
    to authenticated
    using (public.is_admin());

drop policy if exists "Admins can update application status" on public.beta_applications;
create policy "Admins can update application status"
    on public.beta_applications
    for update
    to authenticated
    using (public.is_admin())
    with check (public.is_admin());

-- --------------------------------------------------------------------
-- admins: readable only through is_admin() (security definer) and service_role
-- --------------------------------------------------------------------
revoke select on public.admins from authenticated;
drop policy if exists "Admins can read the admin allow-list" on public.admins;

-- is_admin(): never true for anonymous sign-ins
create or replace function public.is_admin()
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
    select coalesce((auth.jwt() ->> 'is_anonymous')::boolean, false) = false
       and exists (
        select 1
        from public.admins a
        where lower(a.email) = lower(coalesce(auth.jwt() ->> 'email', ''))
    );
$$;

revoke all on function public.is_admin() from public;
grant execute on function public.is_admin() to authenticated;

-- --------------------------------------------------------------------
-- email_unsubscribes: the website adds, admins read
-- --------------------------------------------------------------------
create table if not exists public.email_unsubscribes (
    id          bigint generated always as identity primary key,
    created_at  timestamptz not null default now(),
    email       text not null check (char_length(email) <= 200
                                     and email ~* '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]{2,}$'),
    reason      text check (char_length(reason) <= 60)
);

create unique index if not exists email_unsubscribes_email_key
    on public.email_unsubscribes (lower(email));

alter table public.email_unsubscribes enable row level security;

revoke all on public.email_unsubscribes from anon, authenticated;
grant insert (email, reason) on public.email_unsubscribes to anon;
grant select on public.email_unsubscribes to authenticated;
grant all on public.email_unsubscribes to service_role;

drop policy if exists "Anyone can unsubscribe" on public.email_unsubscribes;
create policy "Anyone can unsubscribe"
    on public.email_unsubscribes
    for insert
    to anon
    with check (true);

drop policy if exists "Admins can read unsubscribes" on public.email_unsubscribes;
create policy "Admins can read unsubscribes"
    on public.email_unsubscribes
    for select
    to authenticated
    using (public.is_admin());

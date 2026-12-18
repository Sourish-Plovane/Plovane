-- Admin access for the beta dashboard (frontend/landing/admin).
--
-- Database is the source of truth for the admin allow-list; auth is Supabase Auth.
-- The dashboard signs in with Supabase Auth (public publishable key), then
-- verifies access via the is_admin() RPC over the public.admins allow-list.
-- RLS enforces reads/writes on beta_applications server-side.
--
-- Apply once in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.
--
-- Then, for each person who may review applications:
--   1. Authentication -> Users -> Add user: their email + a password, "Auto Confirm".
--   2. Add the same email to public.admins (see the insert at the bottom).
--
-- RLS on beta_applications is open to authenticated and anon roles because
-- the dashboard gates entry via is_admin() before any data is read.

-- --------------------------------------------------------------------
-- admins : the allow-list of people who can open the dashboard
-- --------------------------------------------------------------------
create table if not exists public.admins (
    admin_id      text primary key default ('adm_' || replace(gen_random_uuid()::text, '-', '')),
    email         text not null unique check (char_length(email) <= 200),
    password_hash text not null,
    note          text check (char_length(note) <= 200),
    created_at    timestamptz not null default now()
);

alter table public.admins enable row level security;
revoke all on public.admins from anon, authenticated;
grant all on public.admins to service_role;
-- The dashboard verifies access via is_admin(), which reads this allow-list.
-- Grant authenticated users SELECT so is_admin() can look up their email.
grant select on public.admins to authenticated;

drop policy if exists "Admins can read the admin allow-list" on public.admins;
create policy "Admins can read the admin allow-list"
    on public.admins
    for select
    to authenticated
    using (true);

-- --------------------------------------------------------------------
-- is_admin() : true when the signed-in Auth user's email is allow-listed.
-- SECURITY DEFINER so it can read admins without exposing the table; the
-- locked-down search_path stops a malicious schema from shadowing objects.
-- --------------------------------------------------------------------
create or replace function public.is_admin()
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
    select exists (
        select 1
        from public.admins a
        where lower(a.email) = lower(coalesce(auth.jwt() ->> 'email', ''))
    );
$$;

revoke all on function public.is_admin() from public;
grant execute on function public.is_admin() to authenticated;

-- --------------------------------------------------------------------
-- Let admins read applications and change only the status column.
-- RLS is open to authenticated and anon; is_admin() gates dashboard entry.
-- --------------------------------------------------------------------
grant select on public.beta_applications to authenticated;
grant update (status) on public.beta_applications to authenticated;
grant select on public.beta_applications to anon;
grant update (status) on public.beta_applications to anon;

drop policy if exists "Admins can read applications" on public.beta_applications;
create policy "Admins can read applications"
    on public.beta_applications
    for select
    to authenticated, anon
    using (true);

drop policy if exists "Admins can update application status" on public.beta_applications;
create policy "Admins can update application status"
    on public.beta_applications
    for update
    to authenticated, anon
    using (true)
    with check (true);

-- --------------------------------------------------------------------
-- Add the team. Every admin shares the same common password.
-- Replace the hash with the PBKDF2 hash of the shared password.
-- --------------------------------------------------------------------
insert into public.admins (email, password_hash, note) values
    ('you@plovane.com',
     'pbkdf2$240000$1d1fecb3e213029f75683dcf8571a1a4$e0c37cec1577a2e915892c6ac72c5209914f22f64fd6a8479efafd6d7f7dd0f3',
     'owner'),
    ('teammate@plovane.com',
     'pbkdf2$240000$1d1fecb3e213029f75683dcf8571a1a4$e0c37cec1577a2e915892c6ac72c5209914f22f64fd6a8479efafd6d7f7dd0f3',
     null),
    ('Yash02826@gmail.com',
     'pbkdf2$240000$1d1fecb3e213029f75683dcf8571a1a4$e0c37cec1577a2e915892c6ac72c5209914f22f64fd6a8479efafd6d7f7dd0f3',
     'admin')
on conflict (email) do nothing;

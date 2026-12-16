-- Admin access for the beta dashboard (frontend/landing/admin).
--
-- Database is the only source of truth. The public.admins table (email +
-- password_hash) is the sole authority on who can access the dashboard.
-- Auth is handled by the backend /v1/admin/* endpoints, not Supabase Auth.
--
-- Apply once in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.
--
-- Then, for each person who may review applications:
--   1. Add their email + a password_hash to public.admins (see the insert below).
--      Every admin shares the same common password.
--
-- RLS on beta_applications is open to authenticated and anon roles because
-- the backend handles admin authentication before the dashboard can read data.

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

-- --------------------------------------------------------------------
-- Let admins read applications and change only the status column.
-- RLS is open to authenticated and anon; the backend authenticates
-- admins via /v1/admin/* before the dashboard ever touches Supabase.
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

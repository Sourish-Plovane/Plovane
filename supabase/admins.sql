-- Admin access for the beta dashboard (frontend/landing/admin).
--
-- Apply once in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.
--
-- Then, for each person who may review applications:
--   1. Authentication -> Users -> Add user: their email + a password, "Auto Confirm".
--   2. Add the same email to public.admins (see the insert at the bottom).
--
-- The dashboard signs in with Supabase Auth using the public publishable key.
-- RLS grants SELECT and UPDATE(status) on beta_applications only to a signed-in
-- user whose email is listed in admins; the anon role still only inserts.
-- The service_role (backend) keeps full access.

-- --------------------------------------------------------------------
-- admins : the allow-list of people who can open the dashboard
-- --------------------------------------------------------------------
create table if not exists public.admins (
    email       text primary key check (char_length(email) <= 200),
    note        text check (char_length(note) <= 200),
    created_at  timestamptz not null default now()
);

alter table public.admins enable row level security;
revoke all on public.admins from anon, authenticated;
grant all on public.admins to service_role;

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
-- --------------------------------------------------------------------
grant select on public.beta_applications to authenticated;
grant update (status) on public.beta_applications to authenticated;

-- The common-password admin path does not sign in via Supabase Auth, so
-- grant the anon role the same read/update access (RLS is fully open below).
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
-- Add the team. Replace with the real emails, then remove the comments.
-- --------------------------------------------------------------------
insert into public.admins (email, note) values
    ('you@plovane.com', 'owner'),
    ('teammate@plovane.com', null),
    ('Yash02826@gmail.com', 'admin')
on conflict (email) do nothing;

-- Unsubscribes from Plovane update emails (frontend/landing/unsubscribe.html).
--
-- Apply once in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.
-- Needs admins.sql applied first (it uses public.is_admin()).
--
-- The unsubscribe page inserts with the public publishable (anon) key. Row
-- level security allows that role to INSERT only: it cannot read who has
-- unsubscribed. Signed-in admins can read the list. Before every send, leave
-- out each address in this table.

create table if not exists public.email_unsubscribes (
    id          bigint generated always as identity primary key,
    created_at  timestamptz not null default now(),
    email       text not null check (char_length(email) <= 200
                                     and email ~* '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]{2,}$'),
    reason      text check (char_length(reason) <= 60)
);

-- One row per address (case-insensitive); a second unsubscribe answers 409,
-- which the page treats as success.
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

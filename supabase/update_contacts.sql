-- The update list: everyone who gets Plovane progress updates.
--
-- One row per person. Everyone on the list is "all people"; a person who is
-- also trying the product carries the 'tester' tag. Tags are free-form, so
-- more can be added later (for example 'investor' or 'advisor') without a
-- schema change, and the admin dashboard filters on them.
--
-- Apply once in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.
-- Safe to run more than once.
--
-- Access: admins only. There is no anon route to this table at all, because
-- it holds personal contact details and nothing on the public website needs
-- to read or write it. Admins reach it with their own Supabase Auth login,
-- which is checked by public.is_admin() (see supabase/admins.sql).

-- --------------------------------------------------------------------
-- update_contacts : the people on the update list
-- --------------------------------------------------------------------
create table if not exists public.update_contacts (
    id               bigint generated always as identity primary key,
    created_at       timestamptz not null default now(),

    name             text not null check (char_length(name) between 1 and 100),
    email            text not null check (char_length(email) <= 200
                                          and email ~* '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]{2,}$'),

    -- Free-form tags. 'tester' marks someone trying the product; the
    -- dashboard's tester switch adds and removes exactly this value.
    tags             text[] not null default '{}' check (cardinality(tags) <= 10),

    -- Where they came from, e.g. 'email', 'beta form', 'intro'.
    source           text check (char_length(source) <= 60),
    note             text check (char_length(note) <= 500),

    -- Off means they stay on the list but are skipped when an update is sent.
    subscribed       boolean not null default true,

    -- When the last update actually went out to this person.
    last_update_sent timestamptz
);

-- One row per email address, whatever the casing.
create unique index if not exists update_contacts_email_key
    on public.update_contacts (lower(email));

create index if not exists update_contacts_created_at
    on public.update_contacts (created_at desc);

-- GIN index so filtering by tag stays fast as the list grows.
create index if not exists update_contacts_tags
    on public.update_contacts using gin (tags);

-- --------------------------------------------------------------------
-- Admins only. The public website has no access of any kind.
-- --------------------------------------------------------------------
alter table public.update_contacts enable row level security;

revoke all on public.update_contacts from anon, authenticated;
grant all on public.update_contacts to service_role;
grant select, insert, update, delete on public.update_contacts to authenticated;
grant usage, select on sequence public.update_contacts_id_seq to authenticated;

drop policy if exists "Admins can read the update list" on public.update_contacts;
create policy "Admins can read the update list"
    on public.update_contacts
    for select
    to authenticated
    using (public.is_admin());

drop policy if exists "Admins can add to the update list" on public.update_contacts;
create policy "Admins can add to the update list"
    on public.update_contacts
    for insert
    to authenticated
    with check (public.is_admin());

drop policy if exists "Admins can change the update list" on public.update_contacts;
create policy "Admins can change the update list"
    on public.update_contacts
    for update
    to authenticated
    using (public.is_admin())
    with check (public.is_admin());

drop policy if exists "Admins can remove from the update list" on public.update_contacts;
create policy "Admins can remove from the update list"
    on public.update_contacts
    for delete
    to authenticated
    using (public.is_admin());

-- --------------------------------------------------------------------
-- No seed rows. This repository is public, so real names and email
-- addresses must never be committed here. Add people through the
-- dashboard's "Add person" button, which writes straight to this table.
-- --------------------------------------------------------------------

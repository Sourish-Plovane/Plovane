-- Beta applications from the landing page form (frontend/landing).
--
-- Apply once in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.
--
-- The website inserts with the public publishable (anon) key. Row level
-- security allows that role to INSERT only: it cannot read, change or delete
-- any application. Read them in the dashboard (Table Editor) or from a
-- backend that uses the service_role key.

create table if not exists public.beta_applications (
    id          bigint generated always as identity primary key,
    created_at  timestamptz not null default now(),

    -- About you
    name        text not null check (char_length(name) between 1 and 100),
    email       text not null check (char_length(email) <= 200
                                     and email ~* '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]{2,}$'),
    company     text not null check (char_length(company) between 1 and 120),
    role        text not null check (char_length(role) <= 60),
    team_size   text not null check (char_length(team_size) <= 20),
    country     text          check (char_length(country) <= 80),

    -- What you build
    projects    text not null check (char_length(projects) between 1 and 2000),
    links       text          check (char_length(links) <= 300),
    tools       text[] not null default '{}' check (cardinality(tools) <= 10),
    plans       text          check (char_length(plans) <= 1500),
    source      text          check (char_length(source) <= 60),

    -- "I'm 13 or older, and I agree to the Terms and have read the Privacy notice."
    consent     boolean not null check (consent),

    -- For the team: new -> invited / declined
    status      text not null default 'new' check (status in ('new', 'invited', 'declined'))
);

-- One application per email address (case-insensitive).
create unique index if not exists beta_applications_email_key
    on public.beta_applications (lower(email));

create index if not exists beta_applications_created_at
    on public.beta_applications (created_at desc);

-- Insert-only for the public website.
alter table public.beta_applications enable row level security;

revoke all on public.beta_applications from anon, authenticated;
grant insert (name, email, company, role, team_size, country,
              projects, links, tools, plans, source, consent)
    on public.beta_applications to anon;

-- The backend and dashboard read/update applications with the service_role
-- key. It bypasses RLS but still needs the table privileges granted.
grant all on public.beta_applications to service_role;

drop policy if exists "Website can submit applications" on public.beta_applications;
create policy "Website can submit applications"
    on public.beta_applications
    for insert
    to anon
    with check (consent and status = 'new');

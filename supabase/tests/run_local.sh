#!/bin/sh
# Tests supabase/*.sql on a throwaway local Postgres (never the live project): starts one on a Unix socket only,
# adds what Supabase provides (roles anon/authenticated/service_role, auth.jwt(), Supabase's default grants that
# open new tables and functions to anon) and stand-in account-service tables, applies the files twice (they must be re-runnable), runs rls_test.py,
# then stops and deletes the database. Needs initdb/pg_ctl/psql (PostgreSQL 13+) and psycopg2.
# Usage: sh supabase/tests/run_local.sh
set -eu
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(dirname "$HERE"); WORK=$(mktemp -d); PORT=${PGTEST_PORT:-5499}
trap 'pg_ctl -D "$WORK/data" stop -m fast >/dev/null 2>&1 || true; rm -rf "$WORK"' EXIT
initdb -D "$WORK/data" -U postgres --auth=trust >/dev/null
pg_ctl -D "$WORK/data" -o "-p $PORT -k $WORK -c listen_addresses=''" -l "$WORK/pg.log" -w start >/dev/null
psql -h "$WORK" -p "$PORT" -U postgres -v ON_ERROR_STOP=1 -q <<'SQL'
create role anon nologin; create role authenticated nologin; create role service_role nologin bypassrls;
create schema auth;
create function auth.jwt() returns jsonb language sql stable
    as $$ select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb $$;
grant usage on schema auth to anon, authenticated, service_role;
grant execute on all functions in schema auth to anon, authenticated, service_role;
grant usage on schema public to anon, authenticated, service_role;
alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
alter default privileges in schema public grant all on functions to anon, authenticated, service_role;
alter default privileges in schema public grant all on sequences to anon, authenticated, service_role;
SQL
# Stand-ins for two of the account service's tables (it creates them itself, through the database owner).
psql -h "$WORK" -p "$PORT" -U postgres -v ON_ERROR_STOP=1 -q \
  -c "create table public.users (id text primary key, email text); create table public.sessions (id text primary key)"
# The admins table as it stands on the live project (email, note, created_at); admins.sql then finds it and skips it.
psql -h "$WORK" -p "$PORT" -U postgres -v ON_ERROR_STOP=1 -q \
  -c "create table public.admins (email text primary key, note text, created_at timestamptz not null default now())"
for run in 1 2; do
  for f in beta_applications admins email_unsubscribes secure_admin update_contacts lock_auth_service_tables collab; do
    [ -f "$ROOT/$f.sql" ] || continue   # collab.sql is not on every branch
    psql -h "$WORK" -p "$PORT" -U postgres -v ON_ERROR_STOP=1 -q -f "$ROOT/$f.sql" >/dev/null
  done
done
psql -h "$WORK" -p "$PORT" -U postgres -q -c "insert into public.admins (email) values ('admin@example.com')"
python3 "$HERE/rls_test.py" "$WORK" "$PORT"

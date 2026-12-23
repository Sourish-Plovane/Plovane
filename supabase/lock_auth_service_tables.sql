-- Lock the account service's tables away from the public API roles.
--
-- Run in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.
-- Safe to run more than once, and before or after the service creates its tables.
--
-- The account service (plovane-auth) keeps users, sessions and sign-in codes in
-- the public schema and connects as the database owner, so it never needs the
-- anon or authenticated roles. Supabase grants every new public table to those
-- roles by default; row level security already hides the rows, but anon and
-- authenticated were still left with TRUNCATE, TRIGGER and REFERENCES. This
-- takes every privilege on these tables away from both roles.

do $$
declare
    t text;
begin
    foreach t in array array[
        'alembic_version', 'applications', 'audit_events', 'email_verification_tokens',
        'otp_tokens', 'password_reset_tokens', 'permissions', 'role_permissions',
        'roles', 'sessions', 'user_roles', 'users'
    ] loop
        if to_regclass('public.' || t) is not null then
            execute format('revoke all on public.%I from anon, authenticated', t);
            execute format('alter table public.%I enable row level security', t);
        end if;
    end loop;
end
$$;

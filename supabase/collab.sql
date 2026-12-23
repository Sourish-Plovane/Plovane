-- Shared whiteboards: multi-user collaboration (backend/whiteboard/collab.py).
--
-- Review, then apply once: Supabase dashboard -> SQL Editor -> New query ->
-- paste this file -> Run. It is safe to run again (idempotent). Nothing in the
-- app applies it for you. See "Shared whiteboards" in backend/whiteboard/README.md.
--
-- Who is the user? Accounts come from plovane-auth (user ids like
-- 'usr_...'), not Supabase Auth. plovane-auth must hand each signed-in
-- person a JWT signed for this Supabase project with
--     role = 'authenticated', sub = <plovane user id>, email = <email>.
-- Every policy below reads the caller from that token (collab_uid()), so
-- the database itself enforces who may read and write; the local app only
-- ever sends the person's own token plus the public anon key, never the
-- service_role key.
--
-- Security rules (strict, after the beta_applications incident):
--   * RLS is enabled on every table.
--   * anon gets nothing: no table privilege, no function execute.
--   * authenticated gets only the privileges a policy then narrows.
--   * Functions are revoked from PUBLIC (Postgres grants EXECUTE to PUBLIC by
--     default) and granted to authenticated only.
--   * board_events is append-only: no UPDATE or DELETE privilege for anyone
--     but the owner of the table.
--
-- Roles: owner (one per board, manages members and invites), editor (reads
-- and writes the board), viewer (reads only).

-- Needs PostgreSQL 13+ only: gen_random_uuid() and sha256() are built in (no pgcrypto).

-- --------------------------------------------------------------------
-- Who is calling: the plovane user id in the JWT's sub claim.
-- --------------------------------------------------------------------
create or replace function public.collab_uid() returns text
    language sql stable
    set search_path = ''
as $$
    select nullif(coalesce(auth.jwt() ->> 'sub', ''), '')
$$;

-- --------------------------------------------------------------------
-- boards: one row per shared whiteboard
-- --------------------------------------------------------------------
create table if not exists public.boards (
    id            uuid primary key default gen_random_uuid(),
    owner_id      text not null check (char_length(owner_id) between 1 and 100),
    project_name  text not null default '' check (char_length(project_name) <= 200),
    title         text not null default '' check (char_length(title) <= 200),
    snapshot      jsonb not null default '{}'::jsonb,
    snapshot_seq  bigint not null default 0,  -- events up to here are folded into snapshot
    head_seq      bigint not null default 0,  -- last event number handed out
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now()
);

-- --------------------------------------------------------------------
-- board_members: who may open a board, and how
-- --------------------------------------------------------------------
create table if not exists public.board_members (
    board_id   uuid not null references public.boards (id) on delete cascade,
    user_id    text not null check (char_length(user_id) between 1 and 100),
    email      text not null default '' check (char_length(email) <= 200),
    role       text not null check (role in ('owner', 'editor', 'viewer')),
    added_at   timestamptz not null default now(),
    primary key (board_id, user_id)
);

-- Exactly one owner per board.
create unique index if not exists board_members_one_owner
    on public.board_members (board_id) where role = 'owner';
create index if not exists board_members_user on public.board_members (user_id);

-- --------------------------------------------------------------------
-- invites: one-time links; only the SHA-256 of the token is stored
-- --------------------------------------------------------------------
create table if not exists public.invites (
    id          uuid primary key default gen_random_uuid(),
    board_id    uuid not null references public.boards (id) on delete cascade,
    token_hash  text not null unique check (token_hash ~ '^[0-9a-f]{64}$'),
    role        text not null check (role in ('editor', 'viewer')),
    expires_at  timestamptz not null,
    created_by  text not null,
    created_at  timestamptz not null default now(),
    used_by     text,
    used_at     timestamptz,
    revoked     boolean not null default false,
    check (expires_at <= created_at + interval '30 days')
);
create index if not exists invites_board on public.invites (board_id);

-- --------------------------------------------------------------------
-- board_events: append-only operations, numbered per board
-- --------------------------------------------------------------------
create table if not exists public.board_events (
    board_id    uuid not null references public.boards (id) on delete cascade,
    seq         bigint not null,
    user_id     text not null,
    email       text not null default '',
    ops         jsonb not null check (jsonb_typeof(ops) = 'array'),
    created_at  timestamptz not null default now(),
    primary key (board_id, seq)
);

-- --------------------------------------------------------------------
-- board_presence: who is looking now (cursor, selected card)
-- --------------------------------------------------------------------
create table if not exists public.board_presence (
    board_id   uuid not null references public.boards (id) on delete cascade,
    user_id    text not null,
    email      text not null default '',
    color      text not null default '' check (char_length(color) <= 20),
    cursor     jsonb,
    selected   text check (char_length(selected) <= 200),
    seen_at    timestamptz not null default now(),
    primary key (board_id, user_id)
);

-- --------------------------------------------------------------------
-- The caller's role on a board (NULL when not a member). SECURITY DEFINER
-- so policies on board_members can use it without recursing into RLS.
-- --------------------------------------------------------------------
create or replace function public.collab_role(p_board uuid) returns text
    language sql stable security definer
    set search_path = ''
as $$
    select m.role from public.board_members m
     where m.board_id = p_board and m.user_id = public.collab_uid()
$$;

-- The creator of a board becomes its owner member.
create or replace function public.collab_add_owner() returns trigger
    language plpgsql security definer
    set search_path = ''
as $$
begin
    insert into public.board_members (board_id, user_id, email, role)
    values (new.id, new.owner_id, coalesce(auth.jwt() ->> 'email', ''), 'owner');
    return new;
end
$$;

drop trigger if exists boards_add_owner on public.boards;
create trigger boards_add_owner after insert on public.boards
    for each row execute function public.collab_add_owner();

-- --------------------------------------------------------------------
-- Accept an invite: hash the token, check it, add the caller, use it up.
-- --------------------------------------------------------------------
create or replace function public.collab_accept_invite(p_token text)
    returns table (board_id uuid, role text)
    language plpgsql security definer
    set search_path = ''
as $$
declare
    me     text := public.collab_uid();
    inv    public.invites%rowtype;
    have   text;
begin
    if me is null then
        raise exception 'sign in first' using errcode = '28000';
    end if;
    select * into inv from public.invites i
     where i.token_hash = encode(sha256(convert_to(p_token, 'UTF8')), 'hex')
     for update;
    if not found or inv.revoked then
        raise exception 'this invite link is not valid' using errcode = '22023';
    end if;
    if inv.used_by is not null then
        raise exception 'this invite link was already used' using errcode = '22023';
    end if;
    if inv.expires_at < now() then
        raise exception 'this invite link has expired' using errcode = '22023';
    end if;
    select m.role into have from public.board_members m
     where m.board_id = inv.board_id and m.user_id = me;
    if have is null then
        insert into public.board_members (board_id, user_id, email, role)
        values (inv.board_id, me, coalesce(auth.jwt() ->> 'email', ''), inv.role);
        have := inv.role;
    elsif have = 'viewer' and inv.role = 'editor' then
        update public.board_members m set role = 'editor'
         where m.board_id = inv.board_id and m.user_id = me;
        have := 'editor';
    end if;
    update public.invites i set used_by = me, used_at = now() where i.id = inv.id;
    return query select inv.board_id, have;
end
$$;

-- --------------------------------------------------------------------
-- Push operations: editors only. Locks the board row so event numbers are
-- handed out in commit order (a reader polling seq > N never skips one).
-- --------------------------------------------------------------------
create or replace function public.collab_push(p_board uuid, p_ops jsonb) returns bigint
    language plpgsql security definer
    set search_path = ''
as $$
declare
    me   text := public.collab_uid();
    new_seq bigint;
begin
    if coalesce(public.collab_role(p_board), '') not in ('owner', 'editor') then
        raise exception 'only editors can change this board' using errcode = '42501';
    end if;
    if jsonb_typeof(p_ops) <> 'array' or jsonb_array_length(p_ops) = 0 or jsonb_array_length(p_ops) > 500 then
        raise exception 'ops must be a list of 1 to 500 operations' using errcode = '22023';
    end if;
    update public.boards b set head_seq = b.head_seq + 1, updated_at = now()
     where b.id = p_board returning b.head_seq into new_seq;
    insert into public.board_events (board_id, seq, user_id, email, ops)
    values (p_board, new_seq, me, coalesce(auth.jwt() ->> 'email', ''), p_ops);
    return new_seq;
end
$$;

-- Fold events into the snapshot (editors), so new members load fast.
create or replace function public.collab_compact(p_board uuid, p_snapshot jsonb, p_seq bigint) returns void
    language plpgsql security definer
    set search_path = ''
as $$
begin
    if coalesce(public.collab_role(p_board), '') not in ('owner', 'editor') then
        raise exception 'only editors can change this board' using errcode = '42501';
    end if;
    update public.boards b set snapshot = p_snapshot, snapshot_seq = p_seq, updated_at = now()
     where b.id = p_board and p_seq > b.snapshot_seq and p_seq <= b.head_seq;
end
$$;

-- --------------------------------------------------------------------
-- Row Level Security: enabled on every table. (Not FORCEd: the SECURITY DEFINER
-- functions run as the table owner and must read board_members without recursing.)
-- --------------------------------------------------------------------
alter table public.boards          enable row level security;
alter table public.board_members   enable row level security;
alter table public.invites         enable row level security;
alter table public.board_events    enable row level security;
alter table public.board_presence  enable row level security;

-- No access at all for anon; authenticated gets only what policies narrow.
revoke all on public.boards, public.board_members, public.invites, public.board_events, public.board_presence
    from anon, authenticated, public;
-- Column lists keep the event counters and ids out of direct reach.
grant select, delete on public.boards to authenticated;
grant insert (owner_id, project_name, title, snapshot) on public.boards to authenticated;
grant update (project_name, title) on public.boards to authenticated;
grant select, delete on public.board_members to authenticated;
grant update (role) on public.board_members to authenticated;
grant select, delete on public.invites to authenticated;
grant insert (board_id, token_hash, role, expires_at, created_by) on public.invites to authenticated;
grant update (revoked) on public.invites to authenticated;
grant select on public.board_events to authenticated;  -- writes only through collab_push
grant select, insert, update, delete on public.board_presence to authenticated;
grant all on public.boards, public.board_members, public.invites, public.board_events, public.board_presence
    to service_role;

-- boards
drop policy if exists "members read boards" on public.boards;
create policy "members read boards" on public.boards
    for select to authenticated
    using (owner_id = public.collab_uid() or public.collab_role(id) is not null);  -- owner: so INSERT ... RETURNING works
drop policy if exists "people create their own boards" on public.boards;
create policy "people create their own boards" on public.boards
    for insert to authenticated with check (owner_id = public.collab_uid() and head_seq = 0 and snapshot_seq = 0);
drop policy if exists "owner updates board" on public.boards;
create policy "owner updates board" on public.boards
    for update to authenticated using (public.collab_role(id) = 'owner')
    with check (owner_id = public.collab_uid());  -- only title and project_name are granted for update
drop policy if exists "owner deletes board" on public.boards;
create policy "owner deletes board" on public.boards
    for delete to authenticated using (public.collab_role(id) = 'owner');

-- board_members (rows are added by the owner trigger and collab_accept_invite)
drop policy if exists "members read members" on public.board_members;
create policy "members read members" on public.board_members
    for select to authenticated using (public.collab_role(board_id) is not null);
drop policy if exists "owner changes roles" on public.board_members;
create policy "owner changes roles" on public.board_members
    for update to authenticated
    using (public.collab_role(board_id) = 'owner' and role <> 'owner')
    with check (role in ('editor', 'viewer'));
drop policy if exists "owner removes, members leave" on public.board_members;
create policy "owner removes, members leave" on public.board_members
    for delete to authenticated
    using (role <> 'owner' and (public.collab_role(board_id) = 'owner' or user_id = public.collab_uid()));

-- invites: owner only
drop policy if exists "owner reads invites" on public.invites;
create policy "owner reads invites" on public.invites
    for select to authenticated using (public.collab_role(board_id) = 'owner');
drop policy if exists "owner creates invites" on public.invites;
create policy "owner creates invites" on public.invites
    for insert to authenticated
    with check (public.collab_role(board_id) = 'owner' and created_by = public.collab_uid()
                and used_by is null and not revoked and expires_at > now());
drop policy if exists "owner revokes invites" on public.invites;
create policy "owner revokes invites" on public.invites
    for update to authenticated using (public.collab_role(board_id) = 'owner')
    with check (public.collab_role(board_id) = 'owner');
drop policy if exists "owner deletes invites" on public.invites;
create policy "owner deletes invites" on public.invites
    for delete to authenticated using (public.collab_role(board_id) = 'owner');

-- board_events: members read; no insert/update/delete policy (append through collab_push)
drop policy if exists "members read events" on public.board_events;
create policy "members read events" on public.board_events
    for select to authenticated using (public.collab_role(board_id) is not null);

-- board_presence: members read; each member writes only their own row
drop policy if exists "members read presence" on public.board_presence;
create policy "members read presence" on public.board_presence
    for select to authenticated using (public.collab_role(board_id) is not null);
drop policy if exists "members add own presence" on public.board_presence;
create policy "members add own presence" on public.board_presence
    for insert to authenticated
    with check (user_id = public.collab_uid() and public.collab_role(board_id) is not null);
drop policy if exists "members update own presence" on public.board_presence;
create policy "members update own presence" on public.board_presence
    for update to authenticated
    using (user_id = public.collab_uid())
    with check (user_id = public.collab_uid() and public.collab_role(board_id) is not null);
drop policy if exists "members clear own presence" on public.board_presence;
create policy "members clear own presence" on public.board_presence
    for delete to authenticated using (user_id = public.collab_uid());

-- --------------------------------------------------------------------
-- Functions: nobody but signed-in people (and the service) may call them.
-- --------------------------------------------------------------------
revoke all on function public.collab_uid() from public, anon;
revoke all on function public.collab_role(uuid) from public, anon;
revoke all on function public.collab_add_owner() from public, anon, authenticated;
revoke all on function public.collab_accept_invite(text) from public, anon;
revoke all on function public.collab_push(uuid, jsonb) from public, anon;
revoke all on function public.collab_compact(uuid, jsonb, bigint) from public, anon;
grant execute on function public.collab_uid() to authenticated;
grant execute on function public.collab_role(uuid) to authenticated;
grant execute on function public.collab_accept_invite(text) to authenticated;
grant execute on function public.collab_push(uuid, jsonb) to authenticated;
grant execute on function public.collab_compact(uuid, jsonb, bigint) to authenticated;

-- --------------------------------------------------------------------
-- Realtime: stream new events and presence to members (RLS applies), and
-- private channels "board:<id>" for live cursors, members only.
-- --------------------------------------------------------------------
do $$
begin
    if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
        if not exists (select 1 from pg_publication_tables
                        where pubname = 'supabase_realtime' and tablename = 'board_events') then
            alter publication supabase_realtime add table public.board_events;
        end if;
        if not exists (select 1 from pg_publication_tables
                        where pubname = 'supabase_realtime' and tablename = 'board_presence') then
            alter publication supabase_realtime add table public.board_presence;
        end if;
    end if;
    if exists (select 1 from information_schema.tables
                where table_schema = 'realtime' and table_name = 'messages') then
        execute 'drop policy if exists "board members listen" on realtime.messages';
        execute $p$create policy "board members listen" on realtime.messages for select to authenticated
                   using (realtime.topic() like 'board:%'
                          and public.collab_role(nullif(split_part(realtime.topic(), ':', 2), '')::uuid) is not null)$p$;
        execute 'drop policy if exists "board members send" on realtime.messages';
        execute $p$create policy "board members send" on realtime.messages for insert to authenticated
                   with check (realtime.topic() like 'board:%'
                               and public.collab_role(nullif(split_part(realtime.topic(), ':', 2), '')::uuid) is not null)$p$;
    end if;
end
$$;

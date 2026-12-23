"""
Input: argv[1] = Postgres socket folder, argv[2] = port (run_local.sh passes both)
Output: one PASS/FAIL line per check and a total; exit code 1 when any check fails
Processing: Who may do what in supabase/*.sql: anonymous visitors, board owners, editors, viewers and outsiders on
  shared whiteboards (collab.sql, when the branch has it), the beta-application lock-down (#88: beta_applications,
  admins, secure_admin), the update list (#89: update_contacts) and the account service's tables.
  Each check runs in its own transaction as role anon or authenticated, with JWT claims set the way Supabase sets them.
Changed by: Claude Opus 5.5
Date: 2026-12-23
"""
import hashlib, json, sys
import psycopg2

DSN = dict(host=sys.argv[1], port=int(sys.argv[2]) if len(sys.argv) > 2 else 5499, user="postgres", dbname="postgres")
results = []

# Input: who (None for anon, else (user_id, email)), sql (str), args (tuple)
# Output: tuple: ("ok", row count, rows) or ("deny", None, first error line)
# Processing: Runs one statement as that person in its own transaction, with Supabase-style JWT claims.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def run(who, sql, args=()):
    conn = psycopg2.connect(**DSN); conn.autocommit = False; cur = conn.cursor()
    try:
        if who is None:
            cur.execute("set local role anon"); cur.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"role": "anon"}),))
        else:
            uid, email = who
            cur.execute("set local role authenticated")
            cur.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": uid, "email": email, "role": "authenticated"}),))
        cur.execute(sql, args)
        rows = cur.fetchall() if cur.description else None
        count = len(rows) if rows is not None else cur.rowcount
        conn.commit(); got = ("ok", count, rows)
    except Exception as e:
        conn.rollback(); got = ("deny", None, str(e).splitlines()[0])
    finally:
        conn.close()
    return got

# Input: name (str), got (tuple from run), want ("ok", "deny" or an int row count)
# Output: list | None: the rows, so later checks can use ids
# Processing: Compares and prints PASS or FAIL with what came back.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def check(name, got, want):
    status, count, rows = got
    ok = (status == want) if isinstance(want, str) else (status == "ok" and count == want)
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {status} {count} {rows}"))
    return rows

A = ("usr_a", "a@example.com"); B = ("usr_b", "b@example.com"); C = ("usr_c", "c@example.com"); D = ("usr_d", "d@example.com")
H = lambda t: hashlib.sha256(t.encode()).hexdigest()

# --- shared boards (collab.sql) ---
COLLAB = run(("usr_x", "x@example.com"), "select 1 from public.boards limit 1")[2] != "relation \"public.boards\" does not exist"
if COLLAB:
    check("anon cannot read boards", run(None, "select * from public.boards"), "deny")
    check("anon cannot push", run(None, "select public.collab_push(gen_random_uuid(), '[1]'::jsonb)"), "deny")
    rows = check("A creates own board", run(A, "insert into public.boards (owner_id, title) values ('usr_a', 'Demo') returning id"), 1)
    board = rows[0][0]
    check("A is owner member", run(A, "select role from public.board_members where board_id=%s and user_id='usr_a' and role='owner'", (board,)), 1)
    check("A cannot create a board owned by B", run(A, "insert into public.boards (owner_id) values ('usr_b')"), "deny")
    check("B sees no boards", run(B, "select * from public.boards"), 0)
    check("B cannot push to A's board", run(B, "select public.collab_push(%s, '[1]'::jsonb)", (board,)), "deny")
    check("A pushes", run(A, "select public.collab_push(%s, '[{\"op\":1}]'::jsonb)", (board,)), 1)
    check("A creates editor invite", run(A, "insert into public.invites (board_id, token_hash, role, expires_at, created_by) values (%s, %s, 'editor', now() + interval '1 day', 'usr_a')", (board, H("tok-edit"))), 1)
    check("A creates viewer invite", run(A, "insert into public.invites (board_id, token_hash, role, expires_at, created_by) values (%s, %s, 'viewer', now() + interval '1 day', 'usr_a')", (board, H("tok-view"))), 1)
    check("B cannot create invites on A's board", run(B, "insert into public.invites (board_id, token_hash, role, expires_at, created_by) values (%s, %s, 'editor', now() + interval '1 day', 'usr_b')", (board, H("tok-x"))), "deny")
    check("B cannot read invites", run(B, "select * from public.invites"), 0)
    check("B accepts editor invite", run(B, "select * from public.collab_accept_invite('tok-edit')"), 1)
    check("D cannot reuse that invite", run(D, "select * from public.collab_accept_invite('tok-edit')"), "deny")
    check("bad token refused", run(D, "select * from public.collab_accept_invite('nope')"), "deny")
    check("B now sees the board", run(B, "select * from public.boards"), 1)
    check("B (editor) pushes", run(B, "select public.collab_push(%s, '[{\"op\":2}]'::jsonb)", (board,)), 1)
    check("B reads events", run(B, "select * from public.board_events where board_id=%s", (board,)), 2)
    check("B cannot write events directly", run(B, "insert into public.board_events (board_id, seq, user_id, ops) values (%s, 99, 'usr_b', '[]')", (board,)), "deny")
    check("nobody can edit events", run(A, "update public.board_events set ops='[]' where board_id=%s", (board,)), "deny")
    check("B (editor) cannot rename board", run(B, "update public.boards set title='x' where id=%s", (board,)), 0)
    check("B cannot make self owner", run(B, "update public.board_members set role='owner' where board_id=%s and user_id='usr_b'", (board,)), 0)
    check("B cannot delete board", run(B, "delete from public.boards where id=%s", (board,)), 0)
    check("C accepts viewer invite", run(C, "select * from public.collab_accept_invite('tok-view')"), 1)
    check("C (viewer) cannot push", run(C, "select public.collab_push(%s, '[{\"op\":3}]'::jsonb)", (board,)), "deny")
    check("C (viewer) cannot compact", run(C, "select public.collab_compact(%s, '{}'::jsonb, 1)", (board,)), "deny")
    check("C reads board", run(C, "select * from public.boards"), 1)
    check("C adds own presence", run(C, "insert into public.board_presence (board_id, user_id) values (%s, 'usr_c')", (board,)), 1)
    check("C cannot add presence as A", run(C, "insert into public.board_presence (board_id, user_id) values (%s, 'usr_a')", (board,)), "deny")
    check("D (outsider) cannot add presence", run(D, "insert into public.board_presence (board_id, user_id) values (%s, 'usr_d')", (board,)), "deny")
    check("C leaves board", run(C, "delete from public.board_members where board_id=%s and user_id='usr_c'", (board,)), 1)
    check("A renames board", run(A, "update public.boards set title='Renamed' where id=%s", (board,)), 1)
    check("A cannot remove self as owner via role change", run(A, "update public.board_members set role='viewer' where board_id=%s and user_id='usr_a'", (board,)), 0)

# --- beta data (#88: beta_applications.sql, admins.sql, secure_admin.sql) ---
app = ("insert into public.beta_applications (name, email, company, role, team_size, projects, consent) "
       "values ('N', %s, 'Co', 'dev', '1-5', 'p', true)")
check("anon can apply", run(None, app, ("x1@example.com",)), 1)
check("anon cannot read applications", run(None, "select * from public.beta_applications"), "deny")
check("anon cannot change status", run(None, "update public.beta_applications set status='invited'"), "deny")
check("anon cannot delete applications", run(None, "delete from public.beta_applications"), "deny")
check("signed-in non-admin reads none", run(B, "select * from public.beta_applications"), 0)
check("signed-in non-admin cannot change status", run(B, "update public.beta_applications set status='invited'"), 0)
check("anon cannot read admin list", run(None, "select * from public.admins"), "deny")
check("anon can unsubscribe", run(None, "insert into public.email_unsubscribes (email) values ('x1@example.com')"), 1)
check("anon cannot read unsubscribes", run(None, "select * from public.email_unsubscribes"), "deny")
ADMIN = ("usr_admin", "admin@example.com")
check("admin reads applications", run(ADMIN, "select * from public.beta_applications"), 1)
check("admin changes status", run(ADMIN, "update public.beta_applications set status='invited'"), 1)
check("signed-in non-admin cannot read admin list", run(B, "select * from public.admins"), "deny")
check("anon cannot call is_admin", run(None, "select public.is_admin()"), "deny")

# --- update list (#89: update_contacts.sql) ---
person = "insert into public.update_contacts (name, email, tags) values ('P', %s, '{tester}')"
check("anon cannot read update list", run(None, "select * from public.update_contacts"), "deny")
check("anon cannot add to update list", run(None, person, ("p1@example.com",)), "deny")
check("non-admin reads none of update list", run(B, "select * from public.update_contacts"), 0)
check("non-admin cannot add to update list", run(B, person, ("p2@example.com",)), "deny")
check("admin adds to update list", run(ADMIN, person, ("p3@example.com",)), 1)
check("same email in other casing refused", run(ADMIN, person, ("P3@Example.com",)), "deny")
check("admin reads update list", run(ADMIN, "select * from public.update_contacts"), 1)
check("admin unsubscribes someone", run(ADMIN, "update public.update_contacts set subscribed=false"), 1)
check("non-admin cannot change update list", run(B, "update public.update_contacts set subscribed=true"), 0)
check("non-admin cannot delete from update list", run(B, "delete from public.update_contacts"), 0)
check("admin removes from update list", run(ADMIN, "delete from public.update_contacts"), 1)

# --- account service tables (lock_auth_service_tables.sql) ---
for table in ("users", "sessions"):
    check(f"anon cannot read {table}", run(None, f"select * from public.{table}"), "deny")
    check(f"anon cannot truncate {table}", run(None, f"truncate public.{table}"), "deny")
    check(f"signed-in cannot truncate {table}", run(B, f"truncate public.{table}"), "deny")
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)

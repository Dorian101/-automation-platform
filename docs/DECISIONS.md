## 2026-07-06

### Decision
Используем SQLite вместо PostgreSQL.

### Reason
Проект находится на стадии MVP.

### Revisit
После появления нескольких пользователей или необходимости удалённого размещения.

## 2026-07-07

### Decision
Plugin lifecycle moved into BasePlugin.

### Reason
Core must not know plugin implementation details.

### Result
Plugins became self-managed through on_startup() and on_shutdown().

## 2026-07-08

### Decision
Introduce shared Database helper for new repositories.

### Reason
New database components should not duplicate SQLite connection logic.

### Tradeoff
Existing repositories are not migrated yet to avoid unnecessary changes.

## 2026-07-08

### Decision
Use centralized error handling at Dispatcher level.

### Reason
Avoid duplicated exception handling inside plugins.

### Result
All plugin errors are logged consistently through the platform layer.

## 2026-07-14

### Decision
Migrate production storage from SQLite to PostgreSQL.

### Reason
SQLite was sufficient for MVP, but PostgreSQL is more suitable for persistent VPS deployment and future scaling.

### Result
Added PostgreSQL schema management through sql/schema.sql. Repositories migrated to psycopg-based access. VPS deployment now uses PostgreSQL as the primary storage.

## 2026-07-16

### Decision
Introduce SQL migration system for PostgreSQL schema management.

### Reason
Database schema changes must be versioned, reproducible and automatically applied during application startup. Maintaining a single schema.sql file does not scale as the project grows.

### Result
Implemented MigrationRunner with automatic migration discovery and execution. Added schema_migrations table for tracking applied migrations. Database structure is now stored in versioned SQL migration files.

### Tradeoff
Applied migration files become part of project history and must not be modified or removed after deployment.

## 2026-07-16

### Decision
Store database schema exclusively in migration files.

### Reason
A single source of truth is required for database structure. Keeping both schema.sql and migrations would lead to duplication and potential inconsistencies.

### Result
Created baseline migration 001_initial.sql and removed sql/schema.sql. New environments can now create the database schema entirely through migrations.

### Tradeoff
All future schema changes must be implemented through new migration files instead of direct schema editing.

## 2026-08-26

### Decision
Use context managers for all database connections.

### Reason
Repositories previously opened connections manually without guaranteed cleanup. Exceptions between connect() and close() caused connection leaks.

### Result
All repository methods now use `with database.connect() as conn` and `with conn.cursor() as cur`. Connections are automatically closed even on exceptions.

## 2026-08-26

### Decision
Pass shared Database instance to all plugins instead of creating individual instances.

### Reason
Each plugin was creating its own Database() instance, which duplicated connection configuration and made it impossible to share a connection pool in the future.

### Result
main.py creates a single Database instance and passes it to all plugin constructors. MigrationRunner also receives this shared instance.

### Tradeoff
Plugin constructors now accept a database parameter, which is a minor API change.

## 2026-08-26

### Decision
Wrap migrations in explicit transactions with rollback.

### Reason
If a migration SQL partially applied and the INSERT into schema_migrations failed, the migration would be applied but untracked, leaving the database in an inconsistent state.

### Result
apply_migration() now uses try/except with conn.rollback() on failure, ensuring atomicity.

## 2026-08-26

### Decision
Fix timezone handling for reminders to use UTC consistently.

### Reason
remind_at column is TIMESTAMP (without timezone), but datetime.now(UTC) returns timezone-aware datetime. On PostgreSQL servers with non-UTC timezone (e.g. Europe/Moscow), this caused future reminders to be treated as already due.

### Result
remind_at values are now stored as naive UTC strings. The get_due query uses NOW() AT TIME ZONE 'UTC' for consistent comparison.

## 2026-08-26

### Decision
Add database indexes on chat_id columns and reminders.is_sent.

### Reason
All repository queries filter by chat_id, and get_due() filters by is_sent. Without indexes, these are sequential scans that degrade as data grows.

### Result
Created migration 002_add_indexes.sql with indexes on notes.chat_id, reminders.chat_id, reminders.is_sent, clipboard.chat_id.

## 2026-08-26

### Decision
Namespace user identity by transport.

### Reason
`chat_id` is a Telegram concept. A web interface needs its own identity, and
reusing chat_id would make Telegram user 777 and web user 777 the same person.
Different transports are different identity spaces.

### Result
Introduced `Identity` (app/core/identity.py) stored as `kind:id`. Migration
003 changed `user_id` from BIGINT to TEXT in all three tables, prefixing
existing rows with `telegram:`. Repositories now accept `Identity` instead of
an integer chat id.

### Tradeoff
Group ids stay negative and remain valid as strings, but the column can no
longer do numeric range queries.

## 2026-08-26

### Decision
Keep plugin logic transport-independent via execute().

### Reason
Handlers written against aiogram's Message cannot be reused on the web, so
every feature would need two implementations.

### Result
`BasePlugin.execute(command, args, identity)` holds the logic and returns a
transport-agnostic `CommandResult`. `PluginManager` resolves commands from the
plugins' declared `commands` and dispatches. PluginManager.build_router()
produces the Telegram router, the web layer calls the same execute path.

### Tradeoff
Plugins can no longer answer inline or accept arbitrary Telegram-only input
through execute(). Plugins needing that override `router()`, which remains
available as an optional extension point.

## 2026-08-26

### Decision
Introduce a notification channel layer.

### Reason
Reminders must be delivered to whichever transport the user arrived on, but
the reminders worker previously held the bot directly, which is Telegram
specific and blocks any other transport.

### Result
`Notifier` routes to a `NotificationChannel` chosen by `identity.kind`.
TelegramChannel sends through the bot. WebChannel logs, since the web
interface has no inbox yet. RemindersPlugin now depends on Notifier.

### Tradeoff
Web reminders are stored and delivered through a logging stub. The worker
already marks a reminder sent after successful delivery, so a real inbox
means replacing WebChannel only.

## 2026-08-26

### Decision
Add a web interface as a second entry point, sharing the platform process.

### Reason
The user wants a browser alternative to Telegram. Running the web server in
the same process keeps one event loop, one plugin manager and one systemd
unit instead of duplicating bootstrap logic.

### Result
WebServer (app/web/) exposes GET /, GET /api/commands, POST /api/command and
GET /health, bound to WEB_HOST and WEB_PORT. main.py starts polling and the
web server together and stops both in one finally block.

### Tradeoff
Telegram and web availability are coupled: if the bot token is invalid the
web interface does not start, because the process exits early.

## 2026-08-26

### Decision
Defer user accounts, but add a shared-secret header check before the proxy.

### Reason
The web interface must open on a corporate laptop, and there are no other
users. Deferring accounts is reasonable; leaving the endpoint reachable by
anything that can open a socket is not. Identity resolution alone is not
access control.

### Result
Two layers in front of the app: a reverse proxy terminating TLS and
requiring credentials, and a `X-Platform-Auth` shared secret that only the
proxy can supply. The check lives in `verify_access()` and runs as middleware,
so it covers every route including `/health`. `hmac.compare_digest` avoids
timing leaks.

### Tradeoff
The secret must reach Caddy's config, and rotating it means editing two
places. Both layers are still necessary: the proxy protects the network edge,
the secret guarantees nothing bypassed the proxy.

## 2026-08-26

### Decision
Bind the web interface to loopback and use a reverse proxy.

### Reason
Exposing the port directly would mean either no authentication or inventing
authentication inside the app. The proxy keeps TLS, credential handling and
rate limiting outside the platform.

### Result
`WEB_HOST` defaults to `127.0.0.1`, so nothing but the local proxy can reach
the port. Only 443 is opened on the VPS. Documented in docs/DEPLOYMENT.md.

## 2026-08-26

### Decision
Add ruff as dev dependency and pytest test suite.

### Reason
No linting or testing infrastructure existed. Code quality issues (unused imports, formatting, type inconsistencies) went undetected.

### Result
Added ruff with E/F/I/W rules. Added pytest with 87 tests covering identity, command parsing, repositories, migrations, plugins, the manager, notification channels and the web layer. Tests run against a dedicated test database (automation_platform_test).

## 2026-10-06

### Decision
Use Caddy from the Ubuntu 24.04 universe repository, not the official
upstream repository.

### Reason
The deployment target is a single small VPS, and adding a third-party apt
source is another trust relationship and another maintenance surface for
one package. Ubuntu's version receives backported security fixes.

### Result
Caddy 2.6.2. The constraint this imposes: the directive is `basicauth`, not
`basic_auth`, which needs 2.8+. Anyone upgrading Caddy from upstream must
rename it, and anyone reading old notes must not assume the newer name
applies here.

## 2026-10-06

### Decision
Delegate every domain to its nameservers and treat the nameserver provider's
panel as the only place DNS can be edited.

### Reason
Records were first edited in the registrar's panel while the zone was already
served somewhere else. Those edits went to a non-authoritative copy and
silently had no effect — the SOA serial never changed, which was the only
reliable signal that nothing was happening. A registrar and a nameserver can
belong to different companies, and the panel you bought the name from is not
necessarily the one answering for it.

### Result
Both domains point at the nameservers actually serving them. Checking who
serves a zone — `dig NS`, then query those servers directly — before trusting
any panel's display became a documented step in docs/DEPLOYMENT.md.

## 2026-10-06

### Decision
Let Caddy own TLS entirely; reject the free certificate offered with the
domain.

### Reason
Caddy obtains and renews Let's Encrypt certificates on its own. A bundled
certificate requires manual installation and manual renewal once a year, and a
certificate Caddy did not obtain is one it will not renew — so it fails
silently when it expires. That is an extra failure mode with no benefit over
what already works.

### Result
No certificate file on disk to monitor or rotate. Side finding: the TXT
verification record added for the bundled certificate was never present in the
authoritative zone, so that certificate could not have been issued anyway.
Recorded so the next person does not go looking for it.

## 2026-10-06

### Decision
Load `.env` from inside `app/core/config.py`.

### Reason
`Config` reads `os.getenv` into class attributes at import time, but the
entry point called `load_dotenv()` after importing the app modules — too
late. On the server every database setting silently fell back to its default
and the service crash-looped with `fe_sendauth: no password supplied`, which
reads like a database problem rather than an import-order problem.

### Result
Config no longer depends on import order at the entry point. Covered by a
subprocess test in tests/test_config.py that fails if the fix is reverted,
because a module-level ordering bug is invisible to in-process tests.

## 2026-10-06

### Decision
Move authentication out of Caddy and into the application: drop `basicauth`
from the Caddyfile and introduce real accounts with a login page.

### Reason
`basicauth` gives one shared password to everyone. Every request behind it is
indistinguishable from every other, so there is no answer to "who wrote this
note" and no way to remove one person's access without changing the password
for everybody. The credential also lived as a hash in a config file that only
guarded the edge — the application itself trusted anything Caddy forwarded.

The two checks that existed had been conflated. A shared secret in a header
answers "did this come through the proxy", which is a transport property; a
login answers "who is asking", which is an account property. Collapsing them
into one credential is what made per-user data impossible.

### Result
Two layers with separate jobs. `X-Platform-Auth` still proves the request
came through Caddy and is still injected by Caddy, so the user never sees it
and it costs nothing in the interface. The session cookie identifies the user
and is what every plugin already keys its data on — `Identity(WEB, username)`
instead of the fixed `web:default`, which required no change in any plugin or
repository. Caddy is back to doing TLS and nothing else.

## 2026-10-06

### Decision
Hash passwords with `hashlib.scrypt` from the standard library, and store only
the SHA-256 of each session token.

### Reason
`passlib` or `bcrypt` would add a dependency for something Python already
ships. scrypt carries a per-password salt and, unlike plain iteration counts,
demands memory — which is the resource a GPU attack is short of. Parameters
are stored alongside each hash so the cost can be raised later without
invalidating existing accounts.

Storing the token itself would mean a dump of the `sessions` table hands over
live sessions. Storing its digest means the dump is useless, and deleting a
row is enough to log that session out.

### Result
No new dependencies. A leaked `users` table yields hashes that cost 37 ms each
to check; a leaked `sessions` table yields nothing usable. Both are covered in
tests/test_passwords.py and tests/test_accounts.py.

## 2026-10-06

### Decision
Set the test environment at module level in `tests/conftest.py`, above the
first import of the application.

### Reason
`Config` evaluates `os.getenv` once, when its class body runs. The env vars
were being set in a session-scoped fixture, which pytest runs *after*
collecting — that is, after every test module has already imported
`app.core.config`. The values were silently ignored and all 97 tests ran
against the development database, emptying it on every run while appearing
green.

The second half of the same bug: `_clean_db` dropped an explicit list of
tables, so `users` — created by the new migration and missing from that list
— survived, and the next migration failed on `relation "users" already
exists`.

### Result
`conftest.py` carries `# ruff: noqa: E402` deliberately; the imports below the
env block must stay below it. `_clean_db` now drops every table in the public
schema, so a future migration cannot reintroduce the stale-table failure.
Recorded because the suite stayed green throughout, which is exactly what
makes this worth writing down.


## 2026-10-06

### Decision
Do not add the second Caddy listener on `127.0.0.1:8081`.

### Reason
It was the missing half of the SSH-tunnel fallback for the corporate laptop.
A browser cannot send `X-Platform-Auth`, so a plain forward to port 8080 would
have got nothing but `401`; the fix was a second listener on loopback whose
entire job is to inject that header. It would have been extra production
surface serving no user-facing purpose, guarded only so that nobody reached
the app without going through the first listener.

The problem went away instead: the employer issued a corporate MTProto
gateway, and the bot reaches the platform through it with no tunnel at all.

### Result
Nothing to build and nothing extra to guard. `DEPLOYMENT.md` now records why
the tunnel is not the answer rather than leaving a task marked "not
implemented yet".

## 2026-10-06

### Decision
Run backups from a systemd timer calling `python -m app.manage backup`, built
on the `BackupManager` that had been sitting in the codebase uncalled.

### Reason
Two alternatives were on the table: a shell script, or letting the
application schedule its own backups.

A shell script would have been about five lines, but it would have been the
only executable logic in the repository with no test around it, and it would
have been typed onto the server by hand — which is where mistakes are made.
`BackupManager` already existed for pre-migration dumps and was flagged in
`PROJECT_STATE.md` as "exists but is not called"; making it general costs
little, and a `backup` subcommand on the existing `manage.py` costs less than
a new entry point.

Running it from systemd rather than from inside the application is the part
that actually matters: the scheduler has to work when the application cannot,
and a timer has no opinion about whether the platform starts.

### Result
`create_backup(name)` and `prune(retention_days)` replace the migration-only
method, so the same class can serve both a scheduled run and a pre-migration
one later. Dumps are written through a file descriptor opened at mode `0600`
rather than through `pg_dump -f`, which would have created them at the umask
default and only tightened the mode afterwards — the dump carries scrypt
password hashes. A retention of `0` means keep everything, not delete
everything.

12 tests in `tests/test_backup.py`. The restore path was exercised against a
scratch database: tables, ownership, recorded migrations and sequences all
came back. What is still *not* wired is the pre-migration call inside
`MigrationRunner`, and `PROJECT_STATE.md` says so.

## 2026-10-06

### Decision
Add a sign-up page gated by an invite code, replacing the host-only account
creation that had been deliberate until now.

### Reason
The old rule was that a public sign-up form on a private tool is an open
invitation, so accounts were made from the machine only. That was right about
the open form and wrong about the conclusion: the problem was never that a
registration page exists, it was that anybody reaching it could use it.

An invite code separates the two. It has to be typed to get in, it is never
stored, and rotating it does not disturb the accounts that already exist.
Leaving it unset reproduces the old behaviour exactly — no link on the login
page and a 404 on `/signup` — so a deployment that never configures it is no
more exposed than before.

What makes registration acceptable at all is how little a registered account
gets: an isolated namespace and the commands `/notes`, `/reminders`, `/copy`,
`/plugins`, `/help` and `/status`. Nothing executes anything, and nothing
reaches another user's rows.

### Result
`signup_allowed()` refuses an empty configured code even against an empty
submitted one, because `compare_digest` would happily match empty to empty —
that is the single line standing between "variable not set" and an open door.
There is no rate limiting anywhere (Caddy 2.6.2 cannot do it, and the app does
not), so the entropy of the code is the protection; `openssl rand -hex 16`.

The card styles moved into a shared `_styles.html`, because sign in and sign
up are the same layout and two copies would have drifted. 15 tests were added:
the gate itself, failed attempts leaving nothing behind, the
disabled-by-default behaviour, and a check that no template placeholder
survives rendering — a forgotten replacement only ever shows up in a browser.

## 2026-10-09

### Decision
Record a link between a web account and a Telegram chat in its own table,
`telegram_links`, one-to-one in both directions. Do not move the data and do
not merge the two identities.

### Reason
The reminders plugin was written for Telegram: a reminder that arrives as a
sound on one of twenty open tabs is not a reminder. But the web interface is
where the same commands are easiest to type, so reminders set there have to
reach the chat — and that was impossible while `identity.kind` alone decided
delivery, since a `web:` identity lands in `WebChannel`, which logs and drops.

There were two ways to fix that. Merging the identities would have been
simpler — one namespace, no routing decision anywhere — and it was rejected:
`user_id` is a text column in `notes`, `reminders` and `clipboard`, so merging
means rewriting every row, and it would contradict the reason namespacing
exists, namely that one numeric id on two transports is not one person.

Keeping the identities apart and recording the pairing instead costs a lookup
and moves no rows. It also stays reversible: an unlink has nothing to undo,
which a namespace change would not have.

A separate table rather than a column on `users`, because that table is about
web credentials and a link is not an account — it is a statement that two
identities belong to the same person. `UNIQUE` on `telegram_id` enforces the
one-to-one: without it a shared login would silently merge two people's data,
which is the failure the table exists to prevent.

### Result
Storage only. `TelegramLinksRepository` and migration `005_telegram_links.sql`;
`python -m app.manage link-telegram|unlink-telegram|list-links` for the case
where the browser cannot reach Telegram. Re-linking replaces the previous chat
and says so, rather than overwriting it silently.

Nothing reads the link yet — delivery and the shared-data read are the next
two steps — and no authentication through Telegram exists yet, so the link
cannot yet be created from a browser. `Tests: 16 in tests/test_manage_links.py,
17 in tests/test_links.py`, including that linking moves no data.

## 2026-10-09

### Decision
Link accounts through Telegram's own Login Widget rather than a one-time code
typed into the console.

### Reason
Both approaches end with the same table, and both have the user confirm
ownership. The difference is what has to be built and what can go wrong.

A code means a table to store codes with expiry, a limit on guesses (the app
has no rate limiting anywhere, and a short code is exactly what that invites),
a handler in the bot, and a page that copies the code across. The widget means
verifying a signature, and Telegram's own button on a domain registered with
`/setdomain`.

The signature alone is not enough, and this is the part worth being explicit
about: a valid payload proves a real Telegram user signed it, not that the
person at the keyboard is that user. Someone who obtains their own valid
payload could otherwise ask any other browser to submit it, and that person's
account would be linked to the attacker's chat — handing over every reminder
sent to it. So the payload is bound to the browser that asked, with a nonce
issued in an `HttpOnly` cookie and spent on the first use, and `auth_date` is
checked so a captured signature cannot be replayed years later. Two checks
beyond the signature, and the widget was the cheaper place to put them.

### Result
`TELEGRAM_BOT_USERNAME` gates the whole flow: unset means no button and a 404
on the route, which is what a deployment that never registered a domain should
see. `Config.BOT_TOKEN` is read once, in config, rather than by a second
`os.getenv` in `main.py`.

Verification errors are deliberately vague — an unsigned payload, a wrong
signature and a wrong bot all produce one message. Naming the check that
failed tells an attacker which one to work on, and the detail belongs in the
log, which is what the `logger.warning` is for.

26 tests in tests/test_telegram_auth.py for the signature, 30 in
tests/test_telegram_link.py for the flow, including the nonce theft stated as
the attack it prevents. Linking still changes no delivery behaviour: a
reminder set on the web is still dropped by WebChannel until that is the next
step.

## 2026-10-09

### Decision
Route delivery through a resolver in `Notifier` rather than hardcoding Telegram
in the reminders plugin, and give up on a reminder that has nowhere to go.

### Reason
The reminder was written for Telegram. A reminder that arrives as a sound on
one of twenty open tabs is not a reminder, so the web interface had to be able
to reach the chat — and while `identity.kind` alone picked the channel, a
`web:` identity landed in `WebChannel`, which logs and drops.

Hardcoding "reminders go to Telegram" inside the plugin would have been fewer
lines, and it was rejected: it would put transport knowledge in the one place
that had none, and leave `WebChannel` registered but unreachable. A resolver
keeps the decision in one function that returns an identity — which may name a
different transport than the one the request arrived on, which is the whole
point of pairing the accounts.

Nothing is merged and no row is rewritten. Web data stays under `web:<name>`;
what moves is the delivery, so an unlink is still just a delete.

The second half is about a reminder with nowhere to go. It was retried every
thirty seconds for ever, because the loop could not tell "not delivered yet"
from "cannot be delivered at all" — one unlinked account would have filled the
journal indefinitely. `Notifier.deliver` now returns whether anything was sent,
and the worker gives up after three passes. A delivery that *raises* is still
retried for ever, because that one is a Telegram outage and waiting it out is
correct. Linking after two failures still works: the common sequence is setting
a reminder and linking a minute later, and that must not lose it.

### Result
`/status` reports where a reminder from this identity would actually arrive.
A reminder that goes nowhere is otherwise invisible: the command succeeds, the
plugin works, and nothing arrives.

14 tests in tests/test_delivery.py for the routing, 8 in tests/test_plugins.py
for the worker's decisions. The worker was split into `process_due()` so those
decisions can be exercised without a task that never returns.

309 tests pass. A reminder set on the web now reaches the linked chat, and an
unlinked one still reaches `WebChannel` exactly as before.

## 2026-10-09

### Decision
Widen reads across a pair and leave writes where they are.

### Reason
The two namespaces were kept apart so that one numeric id on two transports
could never be mistaken for one person. Pairing them says two identities are
one person, so a note written in the bot has to be readable in the console —
otherwise pairing only changes where reminders go, and half of its value is
missing.

Widening the read is cheap: `PersonResolver.identities()` returns the identity
plus whatever it is paired with, and the repositories take a list. Nothing is
rewritten, so a stored row still records who wrote it and from where, and the
history does not lie about its own provenance.

Widening the *write* would have been wrong in a way that is easy to miss. A
note added on the web would land under the Telegram identity, and unlinking
would then need to put it back — which means moving rows, in the direction that
cannot be verified. Keeping writes where they happen makes unlinking a single
delete, which is what made it safe to make links reversible in the first place.

The clipboard is the exception that proves the rule. It is one buffer shared
between two entry points rather than a history, so `/paste` reads across the
pair and the last write wins whoever made it. Copying a link on the web and
pasting it in the bot is the case the whole feature is for.

### Result
Reads span the pair in both directions, not just from the web: without the
reverse, a pair would be one-directional, which is not the same person. An
identity with no pair — every Telegram user, and any web account that never
linked — resolves to itself, so an unpaired deployment behaves exactly as
before.

`PersonResolver` answers the same question as `LinkedChatResolver` and shares
its dependencies, so the two cannot disagree about who a link belongs to. A
malformed chat id is treated as "no pair" rather than an error, since it
cannot match a stored one.

Writes are unchanged on purpose and are documented as such, so a later change
to the storage model does not quietly alter them. 30 tests in tests/test_person.py,
plus plugin-level tests that the resolver is actually wired through, which is
the part that would otherwise look built and behave unpaired.

339 tests pass.

## 2026-10-09

### Decision
Address a note by its position in the list, never by its row id.

### Reason
Notes had no way to be removed, so they accumulated and nothing said what to do
with them once old. Deletion needs an address, and there were three candidates:
the row id, the text, or a position.

The row id is a global sequence, so printing it tells one person how many notes
other people have written and hands them a number to try. It is an address that
works across accounts, which is the wrong property for the one operation that
must not reach them. The text is not unique and is not typeable reliably.

A position is relative to the list the person is looking at, so it cannot point
at anything they cannot see, and it renumbers itself after a delete — which is
what makes it safe to hold onto an old list. The cost is that position 1 means
"your newest" rather than a fixed thing, which is why the numbering is recomputed
on every read and the error says how many there are.

The repository's delete is scoped to the identities being read as well as to the
id, so widening a read across a linked pair does not leave a note visible in the
console that cannot be deleted from it. That is the same reasoning that made
reading span the pair, and skipping it would have produced a note on screen with
no way to get rid of it.

`entries()` returns `(id, text)` so the plugin can map a position to a row, but
the id is never rendered.

### Result
`/notes` lists numbered, `/del <n>` removes one, `/clear` removes the lot. All
three widen across a linked pair, so a note written in the bot is deletable from
the console and vice versa. Unlinking is still a single delete, because
deletion moved nothing either.

30 tests in tests/test_notes_deletion.py. Existing note tests were updated to
the `(id, text)` shape rather than replaced, so the isolation tests that guard
one account against another are still there.

369 tests pass.

## 2026-10-09

### Erratum: the Login Widget matches a `<script>` element, not a button

### Doing
The console rendered the link offer as a `<button data-telegram-login=...>`
next to the widget's `<script>` tag. Telegram's widget looks for
`script[data-telegram-login]` and replaces that single element with its own
button, so it never matched — the page showed a button that did nothing on
click, and the whole flow looked broken.

### Why it was missed
The markup looked right and the script loaded; only Telegram's own search
could disagree, and it did so silently. Nothing surfaced the mismatch until a
real browser click.

### Rule
Both `data-telegram-login` and `data-auth-url` live on the widget's `<script>`
element. In the console that is `_telegram_panel()` in `app/web/server.py`;
keep the attributes on the script tag, which the widget replaces, and never on
a neighbouring element. Fix: commit `01e3f2b`.

## 2026-10-10

### Decision
Harden the public edges of the web interface: rate limit the two public forms,
send security headers on every response, raise the scrypt cost, bound what a
username can be, and log failed logins.

### Reason
An OWASP pass found the doors that invite the cheap attacks. There was no rate
limiting anywhere — the 2026-10-09 note about the invite code said it then and
it is true of the login form too — so the username and password fields were an
unbounded guessing surface reached from the whole internet. Responses shipped
no CSP, frame or nosniff headers, so the console's HTML could be embedded or
misdeclared by a browser. And a username was accepted with any bytes in it,
which also means it could carry a newline into a log line and forge one.

### How it is done

- **Rate limiting.** An in-process sliding window (`app/web/ratelimit.py`)
  keys on `X-Forwarded-For`, which is trustworthy here because every request
  has already passed the transport check — nothing reaches a rated handler
  without the proxy's header. `/login` is also keyed per username, so one
  account's typos do not lock out a whole network, and a successful login
  clears its own key. Denied attempts are not recorded, keeping memory bounded
  by the limit. In-process is all the sharing there is: the deployment runs
  one web process, so two windows cannot disagree.
- **Security headers.** Attached in a `response_prepare` hook (not a
  middleware), so they reach responses that only an exception produced. CSP is
  `default-src 'self'` plus `https://telegram.org` for the Login Widget,
  `frame-ancestors 'none'`, `object-src 'none'`, `form-action 'self'`;
  `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: no-referrer`. HSTS is emitted only when
  `SESSION_COOKIE_SECURE` is on, i.e. where the site really is TLS.
- **scrypt.** `SCRYPT_N` rose from 2^14 to 2^17, OWASP's non-interactive
  recommendation; `maxmem` follows (128 MiB of working memory now, allowed up
  to 256 MiB). Parameters are recorded per hash, so hashes made at the old
  cost still verify — no password migration.
- **Username.** Restricted to `[A-Za-z0-9._-]`, max 32 characters, at the one
  place names enter the system (`UsersRepository.create`). The alphabet bounds
  what a caller-supplied name can do to a log line; failed logins are logged
  with `%r` on the username for the same reason.
- **Defaults.** `5` login attempts per 60 seconds, `10` sign-ups per hour per
  address; each overridable in `.env`, `0` disables.

### Result
13 new tests: the 429 after the allowance is spent and its reset on success,
the per-username keying, the per-address sign-up limit, the headers present on
HTML and on error responses, HSTS only on secure deployments, the OWASP cost
and old-hash verification, and the username rejections. 382 tests pass. A
fresh deploy also gets `SIGNUP_ATTEMPTS_PER_WINDOW`-style rows in the
documented `.env` template.

The rate-limit settings are new in `.env`, not mandatory: the defaults apply
when nothing is configured, so an existing deployment upgrades to limited
forms just by restarting on the new code.

## 2026-10-10

### Decision
Give the state-changing forms a CSRF token, write the account and linking
events to the log, and stop logging the body of a web notification.

### Reason
The first sprint closed the doors that invite the cheap attacks; this one
closes the one that turns a signed-in session into someone else's action. The
sign-in, sign-up, sign-out and unlink forms were all submittable from any page
that could reach the origin, and nothing recorded that a sign-in, a new
account, a sign-out or a link change had happened — a success and an attack
looked the same in the log. The web notification placeholder, meanwhile,
wrote the whole message into journald, which is not a place a reminder's text
should sit.

### How it is done

- **CSRF (`app/web/csrf.py`).** The two anonymous forms (sign in, sign up) use
  a double submit: the page issues a random token in an HttpOnly, SameSite=Lax
  `platform_csrf` cookie and echoes the same value into a hidden field, and a
  submission is accepted only when the two match. The session-backed forms
  (sign out, unlink) instead carry an HMAC of the session token, derived from a
  per-process secret, so no extra state is stored and a value captured from one
  session does not work in another. The anonymous cookie is deleted once a
  session exists, since from then on the session-derived token is what the
  forms use.
- **Order.** The login and sign-up CSRF check runs before the rate limit and
  before any scrypt work, so a forged submission is not a real attempt and does
  not spend the allowance. A rejected anonymous submission re-renders its form
  with a fresh token and 400; a rejected session-backed one answers 403 in
  plain text, because reloading takes the browser back to the console where a
  fresh token is already rendered.
- **The CSRF cookie is not Secure.** Its value is not a secret — the identical
  string is in the page's HTML — so it needs only to survive the same request
  that carries the session cookie. Marking it Secure would break the forms on
  a deployment the browser already refuses to send the session cookie to,
  without protecting anything the session cookie's own Secure flag does not.
- **Audit logging.** Sign-in, account creation, sign out, and Telegram linking
  and unlinking are logged with `logger.info`, the username with `%r`; the
  `manage` commands log `create-user`, `link-telegram` and `unlink-telegram`
  through their own logger. Failures and rejected tokens stay at `warning`.
- **Web notification text.** `WebChannel` logs the recipient and the message
  length and withholds the text.

### Result
8 new tests: the console hands its forms the session-derived token, a logout
without one is refused and leaves the account standing, a logged-out browser
cannot drive the link button, and the web notification text never reaches the
log. Existing tests were updated to fetch the form and echo its token, the way
a browser does. 390 tests pass.

No new `.env` setting: the CSRF secret is generated per process, so a restart
invalidates outstanding tokens and a fresh page load issues new ones. Nothing
about an existing deployment's configuration changes.

## 2026-10-10

### Decision
Add account administration to the host command line — disable/enable, reset a
password, revoke sessions — and deliberately leave rename out.

### Reason
A leaked credential needs a response that does not depend on the browser, and
until now the only way to disable an account was to edit SQL by hand. The four
operations the owner asked for were disable and enable, a password reset, and a
way to kill a session that has leaked; three of those were missing entirely.

Rename is the odd one. An account's data is keyed by `web:<username>` in
`notes`, `reminders` and `clipboard`, so a rename would silently orphan every
row unless the same transaction rewrote all three tables — and every future
plugin storing a `user_id` would have to be remembered too. That is a trap
worth not setting until identity is anchored to something other than the name,
so rename is deferred rather than half-done.

### How it is done

- **Disable and enable** flip `is_active` through
  `UsersRepository.set_active`. Nothing else needed to change: `authenticate`
  and `resolve_identity` already refuse an inactive account on every sign-in and
  every request, so a disable takes effect immediately. Disabling also revokes
  the account's sessions, so a disable is a complete stop rather than a state
  the browser can keep poking.
- **Reset password** reads the new password with `getpass`, never as an
  argument, exactly like `create-user`. `UsersRepository.set_password` reuses
  `hash_password`, so the same length rule applies, and the new hash is written
  before the sessions are revoked: a password worth changing is a password worth
  assuming is known.
- **Revoke sessions** is `SessionsRepository.delete_for_user`, a single delete
  by `user_id`. The table stores only token digests, so there is no per-token
  lookup to offer and ending them all is the only story simple enough to
  trust. The account and its data are untouched.
- **No data is deleted** by any of the three. A disabled account keeps its
  notes, reminders and clipboard until it is enabled again; the commands only
  change whether it can sign in and whether it has live sessions.
- **Logging.** All four commands write through the `manage` logger, next to the
  web interface's audit events.
- **No migration.** `is_active` already existed (migration `004`), so this is
  repository methods and command-line plumbing only.

### Result
25 new tests: 7 at the repository level (`set_active`, `set_password`,
`delete_for_user`) and 18 in `tests/test_manage_accounts.py` covering the four
commands, including that an unknown account is refused before a password is
read. 415 tests pass. No new `.env` setting and nothing to migrate.

## 2026-10-10

### Decision
Give a plugin a page of its own, and let it declare that it is web-only

### Reason
The first analytics plugin showed that a command is the wrong shape for a
spending breakdown. Everything arrived as a string on the way in and left as
one on the way out: recording a cost meant `/spend 320 еда`, another month
meant a different command, and a chart cannot be built from a sentence. That
is the terminal problem the whole thing was meant to leave behind, reached
from the other direction.

Two ways out. The first was to teach the core a vocabulary for forms and
charts: a small platform feature with a large surface, which every plugin
would depend on and every addition to which would be a decision about the
platform rather than about the plugin. The second is to let a plugin describe
its own page and have the web layer paint the description. The second was
chosen — it moves the same small vocabulary from the core to the one component
that has to know it anyway, and a plugin stops being showable only if the
platform grows a branch for it.

Web-only is declared rather than checked inside the plugin, for the reason
transport independence has always been the rule here: a plugin that inspected
`identity.kind` would have to know it had two transports, and that knowledge
is what the router exists to hold. The commands are still declared, so a chat
answers "web console only" — a refused command and a missing one are different
answers, and only the second is true.

### How it is done
- `BasePlugin.page` is a path or `None`, and the manager builds the route table
  from what plugins declared. Matched on the path, so an unclaimed path has no
  owner and there is nothing to leak.
- `page_view(identity)` returns a description; `page_action(identity, action,
  payload)` handles what the page did and returns the same description with
  the change applied. The payload is never trusted: every value arrives as a
  string and the plugin converts and validates.
- The description travels as JSON and the browser paints it, so the first load
  and every redraw go through one renderer. The server draws no chart and the
  plugin writes no markup. Everything reaching the page goes through
  `textContent`, so a category name is text and never becomes markup.
- `web_only` is refused by `PluginManager.execute`, before the plugin is
  reached.

### Result
The expenses plugin, with a bar chart, a figure table, per-category share and
a comparison against the previous month. Both views come from one aggregation
and cannot disagree.

Money is Decimal end to end against a NUMERIC column, rounded only for
display, so a monthly total still adds up to what was actually spent. The
chart is scaled against the largest category rather than the total: a month
with one dominant cost would otherwise draw every other bar as a sliver, and
the share stays on each bar as a figure so both readings remain available.

The change of month is an action like any other rather than a hidden
parameter, so the month is a part of the same request that draws it.

46 new tests, 484 in total: month arithmetic across a year boundary, a month
number outside the twelve not being given a name, the chart and the table
agreeing, a previous month reported only when there is one, the repository's
storage-language errors translated into something a person can act on, the
page refusing a guest, and two accounts isolated on one page.

## 2026-10-11

### Decision
Model job application stages as a state machine, and draw the funnel from
the stages reached rather than the stages occupied

### Reason
The tracker was going to be a table with a status column, and the status
column was going to be free text. That is a small decision with a large
consequence: a free status can be set to anything, including back to the
opening one, and every conversion percentage above it stops meaning anything.
It is also the part of the schema most likely to come up on an interview, so
it was worth getting right rather than leaving to a dropdown.

Each stage declares which stages may follow it. `offer` and `rejected` are
terminal — an offer has nowhere to go, and a rejection stays in the list
because its count is part of what the funnel reports. The buttons on each row
are drawn from the same declaration the server enforces, so a move that is
not offered is a move that is refused, and a stale page cannot talk the server
into skipping a stage.

The funnel's arithmetic was wrong on the first attempt and a test caught it
before anything was deployed. A status is the stage an application is in
*now*, so an application at `interview` has already been answered. Counting
occupied stages therefore reported 2 answered out of 2 still waiting — a
hundred percent, out of four applications where half had progressed. The
figure that was wanted is how many reached a stage, so each rung is the sum of
that stage and every stage after it. The denominator is everything ever sent,
rejections included: a rejection is an outcome of having applied, so it
belongs in what the shares are of, and excluding it would flatter every later
stage. It is drawn beside the funnel rather than in it — an exit, not a rung,
and a bar there would mean the widths no longer lined up.

Silence is counted only while an answer is outstanding. Days accumulated past
a reply would grow for ever on a row that can never change again and would
say nothing about what is waiting; age stays on every row, because that is a
fact about the application while silence is about waiting. Five days, chosen
as a way of separating "waiting" from "forgotten" rather than as a judgement
about anyone's prospects.

### How it is done
- `STAGES` in the plugin is the single declaration: label, and the stages it
  may move to. The row's buttons are drawn from it and `_set_stage` checks
  against it, so the two cannot disagree.
- The repository enforces nothing about transitions — that is the plugin's
  business, not storage's. The schema's CHECK is what keeps a stored stage
  real on any path that writes one, the same bargain as the positive amount
  on expenses.
- `counts_by_status` is the whole of the funnel's arithmetic. Shares and
  percentages are derived in the plugin, so the chart and the table cannot
  disagree.

### Result
The applications page at `/applications`: a funnel, a table with the moves
each row allows, silence flagged from five days, and a form that refuses a
date in the future — it would sit in the list counting days that have not
happened.

Reads widen across a linked pair like every other read. Writes do not.

40 new tests, 537 in total. Among them: every legal move and every refused
one, a full run through the pipeline, the funnel arithmetic including the bug
that found it, one account's applications invisible to another, and the
machine enforced over the wire rather than only by which buttons are drawn.


## 2026-10-11

### Decision
Open a public demonstration at `/demo`, as a guest namespace rather than an
account

### Reason
A reader arrives from a résumé link. They have no account and are not going to
make one to look at a project: the registration form at the front door is
where the interest goes to die, and the personal console has nothing in it to
show a stranger anyway.

Two ways out. The first was to seed the site with a pre-made account and hand
the credentials out — which means a public account with a public password,
data anyone can edit, and no way to tell a visitor from the owner. The second
is what was chosen: the demonstration is reachable without a session and writes
to a namespace of its own that is never an account.

The guest is `web:guest:<token>`, and the token is the random half of a
cookie. No row in `users`, no password, no session — so there is nothing to
authenticate, nothing to leak from `users`, and cleaning up is a delete by
prefix rather than a walk over accounts. A username is restricted to
`[A-Za-z0-9._-]`, which cannot contain a colon, so `guest:…` cannot collide
with an account by construction rather than by convention.

The three rules the module rests on, each because breaking it is a hole rather
than a crash:

- **A guest never resolves a session.** The handlers build the identity from
  the cookie and from nothing else. The demonstration is the only part of the
  site reachable without signing in, so it is the only part that must not be
  able to act as somebody. A test reads the module's source and fails if a
  call to identity resolution appears — crude, but it fails on the day someone
  adds one rather than after it ships.
- **A guest is capped.** The page is on the open internet and its namespace is
  the only one an anonymous visitor can write to. Counted against the
  database, not kept in the process, because a counter resets on every restart
  and that is exactly when a cap is still needed.
- **A guest never becomes an account.** Nothing to disable, nothing to rename,
  nothing to delete an account for.

Namespaces are filled on arrival rather than on a schedule: a guest with
nothing in it is seeded, and one whose rows were cleaned up is seeded again.
That is why the cleaner can run at any time without coordinating with anything
— a visitor never meets an empty demonstration, because arriving is what fills
it. The seed is the plugin's own `seed_demo`, because what would be sensible
to show is a fact about the plugin; the demonstration page inventing expenses
would make it know about both.

### How it is done
- `app/web/demo.py` holds the whole of it, including its own route
  registration, so the reachable-without-a-session surface is something a
  reader can check in one place rather than something to hunt for in the route
  table.
- The rendering moved to `app/web/pages.py` and is shared: the same function
  paints the account's page and the guest's. The demonstration is not a second
  front end, it is these plugins with a different identity in front of them.
- `is_public_demo_path` matches the prefix *and* the slash. A bare
  `startswith("/demo")` would also have opened `/demoted`.
- `python -m app.manage prune-guests`, run from a timer for the same reason
  backups are: the demonstration should not grow while the application is
  unable to start.
- `/about` links to it and says the data is invented and that registering is
  not needed. It is said on the page as well as on the landing: a
  demonstration that does not declare its numbers fictitious reads as a leak
  of somebody's real spending.

### Result
`/demo` lists whatever pages the plugins declare, so a third plugin appears
there without the landing page being edited. Each page is fully interactive —
the same forms, the same actions, the same refusals — against the guest's own
data.

23 tests: the prefix test refusing `/demoted`, two visitors not sharing, a
namespace surviving between requests, the banner, the caps, pruning leaving an
account untouched, and the structural check that the module never resolves a
session. 586 pass.

## 2026-10-19

### Decision
Read the visit log a page at a time, and cut the owner's own events out in the query

### Reason
The log is an event log that only grows, and the page read the first two
hundred rows of it and stopped. Worse, the two numbers on the page were about
different sets: the count was taken over the whole log, and the table was the
first two hundred rows, so the number a reader saw and the rows under it did
not agree even before a filter was applied.

The `hide=1` box made that worse rather than better, because it was applied in
Python to rows the page had already chosen. Hiding the administrator was
therefore a filter over the slice, not over the log: the total counted their
visits, the table did not show them, and a page that says one number above a
table of a different size is a small thing to wonder about every time.

The fix is not to filter earlier but to ask for the same thing in one place.
The exclusion is now a condition of the query, `count` takes it too, and the
two are cut by the same line. The total is the number of rows the log holds
for other readers, and it matches the table under it.

The exclusion is written `IS DISTINCT FROM` and not `!=`, and that is not
stylistic. A visit by a reader with no session has no identity at all, and
`NULL != 'web:somebody'` is not true in SQL — a `!=` would have silently
dropped every anonymous row from the count the moment the owner asked to be
hidden, which is the opposite of what the box is for.

### How it is done
- `VisitsRepository.recent` takes an `offset` and an `exclude`; `count` takes
  the same exclusion. Both build their condition through one helper, so
  reading and counting cannot drift apart.
- The page reads `page=2`, fifty rows to a page. A page number past the last
  is clamped to the last rather than answered with an empty table, so a stale
  link lands on real rows.
- The filter and the box travel with the pager, because a reader who narrowed
  the log and then turned the page expects to still be looking at the same
  narrowing.
- The count line says three things: how many events the log holds, how many of
  them the filter keeps, and which of those are on the screen. The filter's
  number only appears when it differs, because a page with no filter has one
  total and not two of the same.

### Result
782 tests. The paging ones count connections rather than seconds, because
seconds would be slow and flaky: five events opened twenty-one connections and
thirty-five opened eighty-one before the fix, and the numbers are the same now.

The same investigation found the cause of a four-second page, which was not
where it was looked for. The visitor's own events were excluded by asking who
the owner is — two queries, two connections — **once per row**, and there is
no connection pool, so a page of two hundred events opened four hundred
connections to PostgreSQL. The server was never slow: fifty measurements from
the host itself never passed 0.146 s, and the delay was identical with the
proxy off. The mistake worth recording is that all fifty of those probes were
`/about` and `/login`, and the slow page was never measured, so the page was
exonerated by a measurement that could not have found anything.

## 2026-10-19

### Decision
Keep the owner's own measuring out of the visit log with a secret, not with an address

### Reason
The log records pages looked at and nothing about who looked: no address is
stored, deliberately, because an address would tell the owner nothing they did
not already have. The consequence is that the owner's own checking sits in the
same table as a stranger's, and the only thing that could tell them apart was
an address compared on the way in and then thrown away.

An address is the wrong filter for most of the work done against the site.
It is written on one machine, so it stops matching the moment that machine's
address changes, and it says nothing about a request made from anywhere else.
Measuring the site from a laptop on a different network, or through a proxy,
arrives from an address that is on no list — and every such request is
recorded as somebody visiting. That is not a hypothetical cost: measuring the
site once put a hundred and thirty rows into the table in an afternoon.

The alternative of not measuring the public pages was rejected. Ordinary work
visits them, and asking a tool to keep away from the pages it was asked to
look at is not a rule that survives a week.

### How it is done
- `VISIT_PROBE_TOKEN` and the `X-Platform-Probe` header. A request carrying it
  leaves no row, from whatever address it came, and covers sign-ins as well as
  page views.
- Compared in the same place the address is compared — on the way in, and
  never stored, so nothing is added to any table.
- Empty trusts nothing. `compare_digest` calls two empty strings equal, so an
  unset token compared against a missing header would have trusted every
  request on the site. The empty check comes first for the same reason it does
  in the invite code.
- Caddy passes the header through without being configured to, which was
  checked by asking for a page with it and watching the log stay empty, not by
  reading the config.

### Result
It is a shared secret and not a credential, and the documentation says so
where somebody will read it before relying on it: anyone holding the value can
keep themselves out of the log, and a header is no secret against someone
determined to send one. It is not a way to refuse a visitor, and the log was
never an audit trail.

## 2026-10-19

### Decision
The demonstration's front door mints the same guest its pages do

### Reason
A visitor arriving at `/demo` was recorded with no name at all, and the guest
namespace began at the first click into a plugin page. The result on screen
was one person as two rows with nothing joining them — an unnamed arrival and
a named visit — which is the question the page is opened to answer.

The old behaviour was deliberate, and the reason was recorded next to the test
that held it: a namespace for somebody who never clicked would be a row per
passer-by for nothing. But the namespace was never the cost. A token is a
cookie; rows appear only when a page is opened, which is what `_view` does and
the landing does not call. Arriving cost a cookie and a log row and nothing
else, while what it saved was nothing at all.

The "came and went without clicking" signal is not lost by this. It becomes a
token appearing exactly once, on `/demo`, on its own — which says more than an
unnamed row did, because an unnamed row read the same way as an unnamed row
from anybody else.

### How it is done
- `landing` calls `read_guest` and `set_guest_cookie`, as the plugin page and
  the action route already did, and leaves the identity on the request.
- The test that asserted the opposite was rewritten rather than deleted, and
  its reasoning kept: the exclusion of a namespace per passer-by is still
  true, it simply was never what the landing did.

### Result
Six rows under one token across three pages and two browser sessions, against
twenty-seven tokens with one row each before. The reason for the many was
never a second bug: it was a fresh browser context each time, and a fresh
context is a fresh cookie, which is correct.

## 2026-10-19

### Decision
Leave HTTP/3 enabled, and record that the hypothesis behind disabling it was wrong

### Reason
A five-second delay on one page of the administration area was measured, and
the trail of suspects ran through the server, the proxy and the protocol. The
server was excluded by fifty measurements on the host itself. The proxy was
excluded by the delay being identical with it off. The protocol was not
excluded: the browser spoke h3 and a command line spoke h2, over the same
connection to the same server, with four hundred milliseconds against eight
seconds.

HTTP/3 was therefore disabled in Caddy. It changed nothing, and the change was
reverted rather than left behind on a theory that had been measured wrong. The
delay was in the application all along.

It is recorded because the reasoning was not wrong — UDP is genuinely worse
where it is throttled, and a Russian reader on a corporate network is exactly
the case where it would be — and because the measurement that settled it is
the one worth keeping: aiohttp's access log writes the time the request
started in brackets and the time the line was written in the prefix, and the
gap between them is the duration, on every request, for free.

## 2026-10-19

### Decision
Refuse a web reminder for an account that has nowhere to receive it, instead of
storing it and dropping it silently

### Reason
A reminder created on the web for an account with no Telegram link was written
and then lost at first delivery. The delivery layer reported it as delivered —
`WebChannel` logs and drops, and `Notifier` handed that back as success — so
the worker marked it sent and the person was never told. The "give up after
three passes" path that the docs promised existed in the worker but was never
reachable, because the web placeholder always reported true.

The fix stops the loss at the point it starts. A web account with no link has
nowhere for a reminder to go, so the command refuses at create time and says
why: reminders are delivered to Telegram, and this account is not linked. There
is no grace period to hold the reminder open for, because the person is told up
front and nothing about the reminder changes by waiting.

### How it is done
- `NotificationChannel.deliver` returns whether the message actually left the
  app: `TelegramChannel` returns true after a real send, `WebChannel` returns
  false.
- `Notifier.deliver` forwards the channel's answer rather than always true, and
  a new `Notifier.destination` exposes the resolver without sending, so a
  caller can ask where a message would go before writing it.
- The reminders plugin asks `Notifier.destination` before storing the row and
  refuses a web identity whose destination is not Telegram.

### Result
Linked accounts and Telegram users are unchanged: they still deliver to the
chat. A web account with no link is told to link first instead of losing the
reminder. The worker's "three passes, then give up" path stays for reminders
left behind by the old behaviour, and a delivery that raises is still retried
indefinitely — that is an outage.

784 tests pass.

## 2026-10-19

### Decision
Put a connection pool in front of PostgreSQL instead of opening a connection
per query

### Reason
`Database.connect` opened a fresh connection for every query. That is fine
while queries are counted, and it is what made the visit-log page cost four
seconds once: two hundred events, four hundred connections, none of them slow
on their own. The fix back then was to ask once rather than once per row, which
masked the underlying cost but left it for the next loop that forgot to.

The pool removes the cost rather than relying on each caller being careful. It
also caps connection count, which is the database's defence against a request
spike: no more than a fixed number of connections are ever open at once,
whatever the request rate.

### How it is done
- `Database` wraps `psycopg_pool.ConnectionPool`, opened lazily on the first
  `connect()` and returned to the server by `close()`, which `main.py` calls on
  shutdown.
- `connect()` still returns a context manager with the same `with database.connect()
  as conn` shape every repository already used, so no repository changed. The
  pool commits on a clean exit and rolls back on an exception.
- The sizes are configuration, not constants: `DB_POOL_MIN_SIZE` (0),
  `DB_POOL_MAX_SIZE` (20) and `DB_POOL_TIMEOUT_SECONDS` (5), so a request that
  cannot borrow a connection fails fast instead of queueing on a full pool.

### Known limitation (noted 2026-11-07)
The pool is synchronous and the bot, the web server and the background workers
share one event loop. Every query blocks that loop for its duration, and a
request waiting for a free connection blocks it for up to
`DB_POOL_TIMEOUT_SECONDS`. At the current load (one owner, short indexed
queries) this does not show. Moving to `AsyncConnectionPool` means making every
repository method async and touching every caller, so it is left until one of
these appears: request latency that tracks database time, pool timeouts in
`/admin/errors`, or a query that is slow by design (reports, exports).

### Result
The test suite reuses one pool for the whole run rather than creating hundreds
of short-lived ones, which is what the full run exposed: a pool carries
background threads, so a fresh `Database` per test was a cost with no benefit.
784 tests pass. The "no connection pool" limitation is gone from the project
state.

## 2026-10-20

### Decision
List and cancel reminders by position, the way notes are addressed

### Reason
A reminder, once set, could not be seen or removed: there was nothing to
answer "what is coming up" or "that one is stale, take it back". The notes
plugin had already settled the addressing question — a note is deleted by its
position in the numbered list, never by row id — and a reminder wants the same
answer for the same reason: the id is a global sequence, so printing it leaks
how many reminders other people have and hands out a number to guess.

### How it is done
- `RemindersRepository.entries` returns the unsent reminders soonest first, and
  `delete` removes one scoped to the account and to the unsent state.
- The plugin answers `/reminders` with a numbered list and `/cancel <n>` with a
  removal by that position, refusing a number past the end or a non-number.
- The timestamp is shown in the reader's local time with the offset named, so
  "soon" can be compared against the clock on the wall.

### Result
A reminder is now cancellable the moment it is set, and what is coming is
visible without waiting for a delivery. 796 tests pass.

## 2026-10-20

### Decision
Turn the console's command list into clickable chips instead of plain text

### Reason
The console listed every command as `<code>` text with its description, so a
reader still had to type a command out by hand. The point of a web console is
to make the same commands the bot takes easier to reach, and a list you cannot
act on only shows what there is to remember.

The decision pulled against a bigger option and picked the small one. A command
signature — name, parameters, types — would let the page build real forms and
validate before calling, but that is a change to the plugin contract and to
`/api/commands`, and nothing in this step needed it. A chip that puts the
command into the input box gets the keyboard out of the way for the same cost
as the description already on the page.

### How it is done
- Each command in the list renders as a `<button class="chip">` rather than
  `<code>`. A click sets the input to `command + " "` and focuses it, so a
  command with arguments is one click plus the text, and a command without
  arguments runs as-is — the trailing space is harmless because the command is
  parsed after trimming.
- The chips are built from the same `/api/commands` payload the console already
  fetched, so no server change and no new contract. The button uses
  `textContent`, so a command name is text and never markup.

### Result
The command list is clickable on every transport that renders it, and nothing
below the surface moved. 796 tests pass.

## 2026-10-20

### Decision
Ship a share preview image, and give the site one mark — a hub, not a chat
bubble

### Reason
A résumé link is passed on in chat, and every share preview arrived as a bare
title because there was no `og:image`. Meanwhile the favicon was three stacked
bars, which reads as a messenger logo — message bubbles or a burger menu —
and the platform is neither. A preview image is the first binary asset the
repository would carry, which is the reason it had been deferred; it stops
being a reason once the image is reproducible from text.

Both problems are one problem: the site had no mark of its own. The platform's
shape is a hub that plugins plug into — `PluginManager` in the middle, the
six plugins around it, reachable from two transports — so the mark is that: a
core with modules radiating off it, joined by lines. Structure, not a
conversation.

### How it is done
- `app/web/favicon.svg` is redrawn as the new mark: a blue core, four corner
  modules, four spokes. It replaces the three bars.
- The preview is drawn as `app/web/og-image.svg` and rasterised to
  `app/web/og-image.png` at 1200×630. The PNG is what the `og:image` tag
  points at, because the parsers that render previews do not render SVG; the
  SVG stays beside it so the look is changed and re-rendered, never edited as
  a binary.
- `_share_tags` in `app/web/server.py` now emits `og:image`,
  `og:image:width` and `og:image:height` when `PUBLIC_BASE_URL` is set, and
  the Twitter card widened from `summary` to `summary_large_image`. A new
  `/og-image.png` route serves the file without a session, the same way the
  favicon does.

### Result
A shared link now carries a picture, and the tab icon and the preview show one
mark instead of two. 799 tests pass.

## 2026-10-20

### Decision
Let the share preview image through robots.txt

### Reason
The preview showed the title and description but no picture. The page the
messenger reads — `/about` — is allowed, so the text rendered from the first
request. The picture is a second request, for `/og-image.png`, and `Disallow: /`
refused it: a bot that respects robots.txt reads the page and then refuses the
image the page names. The fix is the same one the sitemap already needed, and
for the same reason — a file that is not page content still has to be
fetchable, or an entry point that depends on it fails in the least diagnosable
way: a 200 on one request and silence on the next.

### How it is done
- `_robots` in `app/web/server.py` adds `Allow: /og-image.png` beside
  `Allow: /sitemap.xml`, with a comment naming why the image is not page
  content to index, only something to fetch.

### Result
A shared link can now carry its picture end to end. 800 tests pass.

## 2026-10-20

### Decision
Run an argument-less command from its chip, and name which commands take one

### Reason
Every chip did the same thing: put the command in the input box. That leaves a
reader typing Enter after clicking `/notes`, `/help` or `/status`, when there is
nothing left to type. The console needs to know the difference between a
command that is complete on its own and one that needs the reader's input, and
the difference has to ride the metadata rather than a hardcoded list in the
page — a page that knows which commands take arguments is a page that forgets
one the day a plugin adds a command.

A plugin already declares `commands` (command → description). The new
`command_args` sits beside it and carries the argument placeholder for the
commands that need one; a command absent from it takes no argument.

### How it is done
- `BasePlugin` gains `command_args: dict[str, str]`, defaulting to `{}`. The
  plugins declare only the commands that take an argument: notes, reminders and
  clipboard fill it; system needs none.
- `/api/commands` includes `command_args`, so the console reads the rule rather
  than knowing it.
- The console's chip handler runs a command with no argument on the click, and
  puts one with an argument into the input box as before. The shared
  `execute()` from the form is reused, and focus is no longer forced back to
  the box after a chip-run command.

### Result
`/notes`, `/reminders`, `/paste`, `/plugins`, `/help` and `/status` run in one
click; the argument-taking commands still land in the box to be completed.
801 tests pass.

## 2026-10-20

### Decision
Give a command with arguments a labelled form instead of a bare text box

### Reason
Sprint one made the chips know the difference between a complete command and
one that needs input. This one acts on it for the commands that do: putting
`/add ` into the box and asking the reader to type the rest still leaves the
reader typing, and a command like `/remind` needs two things — minutes and
text — that a single box cannot hint at. Fields with labels do what a chat
line cannot: name each argument and stop the reader guessing its order.

The metadata already carried the seed, and this is the point where it grows
up. `command_args` was a placeholder string; it becomes a list of
`(type, label)` fields, so the page can draw the right input for each and a
prompt under it. The values are joined by spaces back into the `args` string
the command already parses, so the server and the plugins stayed untouched —
only the shape the page receives changed.

### How it is done
- `BasePlugin.command_args` becomes `dict[str, list[tuple[str, str]]]`: each
  field is a `(type, label)` pair, `type` being `text` or `number`.
- Notes declares `/add` as one `text` field and `/del` as one `number`;
  reminders declares `/remind` as `number` minutes then `text`; clipboard
  declares `/copy` as `text`. System still needs none.
- `/api/commands` serialises the fields to `[{type, label}]` per command.
- The console renders a command with arguments as a small form under its chip:
  one labelled input per field plus a "Выполнить" button. Clicking runs the
  command with the space-joined values; clicking an argument-less command
  still runs it at once. Focus returns to the main input after a run, the same
  as a manual submit.

### Result
A command with arguments is answered by filling in labelled fields, and a
command without them by one click. 802 tests pass.

## 2026-10-20

### Decision
Render reminder times in `DISPLAY_TIMEZONE`, and make running a command from
the list give back an answer in place

### Reason
Three rough edges from the console work:

- A chip or form runs a command, but the result is drawn in the panel above
  the command list, so a reader who just clicked has to scroll back up to find
  out what happened — and often does not, which reads as "nothing happened".
- Opening a form for one command left the forms of others open, so the list
  accumulated half-filled inputs that meant nothing.
- `/reminders` showed the due time in the host's own zone — UTC on this box —
  while the reader's wall is Moscow. The administration pages already carried
  `DISPLAY_TIMEZONE` for exactly this; reminders had simply stopped short of
  using it and converted to the process zone instead.

### How it is done
- `_format_remind_at` converts the stored naive UTC timestamp into
  `ZoneInfo(Config.DISPLAY_TIMEZONE)` rather than `astimezone()` with no
  argument, matching how `/admin/visits` already renders times.
- The console's `execute()` takes a `reveal` flag: a command run from a chip
  or form scrolls the result panel into view and briefly highlights it, while
  a manually submitted command does not — the reader is already looking at the
  box. A manual submit is the one that clears the input.
- Opening an argument form removes every other open form first, so at most one
  is ever showing.

### Result
A click out of the command list now answers "done" without a trip up the page,
and the times it reports are on the reader's own clock. 803 tests pass.

## 2026-10-20

### Decision
Give the administrative area a status page that answers "is it healthy" at a
glance

### Reason
`/admin` opened on the user list because that was the only thing in it, and the
only way to know the platform was alive was the health endpoint plus a look at
the host by hand. The deploy already restarts the service and tails the journal,
but the person running it had no single place that says disk, memory, load and
the newest backup without a trip to the shell. A dashboard is the page the area
was missing: it reads across every plugin's tables, which is the administrative
area's whole job.

The system figures are read from `/proc` and `os.statvfs` rather than `psutil`.
The service already runs under a systemd sandbox that keeps `/proc` readable,
`statvfs` is a read-only call the strict mount does not block, and a dependency
for three numbers is not needed.

### How it is done
- `app/web/system.py` reads disk, memory and load from the standard library only,
  returning `None` rather than zero when a figure cannot be read — a dashboard
  printing `0 B` on a host that keeps its memory elsewhere is lying about an idle
  box, and the page renders `None` as `—`.
- `/admin/status` renders a frame once; `/admin/status/data` returns one JSON
  snapshot the page refreshes every thirty seconds, so watching the disk does not
  mean reloading. The database counts are one `SELECT count(*)` per table rather
  than a join, so one slow table does not take the rest down with it.
- `/admin` now redirects to `/admin/status`, the overview, rather than to the
  user list.

### Result
The administrative area opens on a page that says whether the platform is
healthy without a click, and every figure is honest about what it could not
read. 808 tests pass.

## 2026-10-21

### Decision
Make the status page's labels read plainly, and drop the disk row that
duplicated the root volume

### Reason
Three things about the first cut read wrong:

- The disk card showed the backups' free space next to the root's, but both
  live on `/dev/sda1` — the same volume — so the two numbers were the same and
  the extra row only suggested there was a second disk. The backups' own size
  is already the backups card's job.
- `Load 1м` is jargon, and `Доступно`/`Используется` are less direct than
  `Свободно`/`Занято`. A status page is read for its numbers, and its labels
  should not need translating twice.
- `Последний визит` was formatted with `isoformat`, which carried a `+03:00`
  offset that lengthened the line until it overflowed the card. The visits and
  backups already rendered wall-clock times without an offset; this one had
  simply not been brought into line.

### How it is done
- The disk card is two rows — `Свободно` and `Занято` — and `system.disk`
  now reports the root volume only; the `backups` volume key and its helper
  are gone, since nothing reads them.
- Labels across the cards are plain words: `Средняя за минуту`, `Всего
  файлов`, `Создан`, `Занимают`.
- `_last_visit` formats `%d.%m.%Y %H:%M` in `DISPLAY_TIMEZONE`, matching the
  backups' timestamp, and the template stops doing its own `replace('T', ' ')`.
- The timestamp and the backup file name are allowed to wrap (`overflow-wrap:
  anywhere`, `min-width: 0`) so a long value breaks instead of spilling past
  the card, while the byte counts stay on one line.

### Result
The status page reads in plain terms, the disk card no longer shows a second
volume that does not exist, and nothing overflows the card. 810 tests pass.

## 2026-10-21

### Decision
Record a visit's referring origin, never its full URL

### Reason
The log answered when a visit happened but not where it came from: a stranger
arriving from a link on another site or from a search engine left the same
row as somebody who typed the address in. The question "which site led here"
is the one an owner wants answered, and it is what the `Referer` header is
for.

The full header is more than the answer. A search engine sends its result
path and the query typed into it, and a log of visits is not a log of
searches. Keeping only the origin — `https://example.com` — answers the
question without collecting it, which is the same reason the table stores no
address. Modern browsers already shorten a cross-site referrer to its origin,
so the shortening is also the honest description of what usually arrives.

### How it is done
- Migration `010_visits_referrer.sql` adds a nullable `referrer` column.
- `VisitsRepository.record` writes it and `recent` reads it, as a field on
  `Visit` defaulting to None.
- `_referrer_origin` in `server.py` reads the `Referer` header and keeps only
  scheme + host, rejecting anything unparseable or not http(s); the visit
  middleware passes its result through to `record`.
- `/admin/visits` gains an «Откуда» column, escaped like the path because the
  value came from a header and is data, not markup.

### Result
The log now says which site led a visitor here, up to its domain, and a direct
visit still reads as no referrer. 813 tests pass.

## 2026-10-23

### Decision
Give tasks their own page, drawn as a kanban board rather than a list

### Reason
A to-do pile is where things go to be remembered, so it grows. The tools that
store one only as a long vertical list make a pile that is painful to read past
a few dozen entries, and that is exactly the point a pile is worth having.

The answer is a board, not a table: three columns — todo, doing, done — and a
card that moves between them. The status is the one thing a board's columns
can express without inventing a filter UI, and it is the one attribute that
says what a person does with a pile: they pick from it, work on it, finish it.

The state machine is small but kept explicit, the same bargain as the
applications funnel: todo → doing → done, with the reverse of each move so a
mistake is not a one-way door, and a jump over a status is refused rather than
silently accepted. A card opens on click and every attribute edits in place,
so an empty priority or deadline reads as empty and is one click from being
filled.

### How it is done
- Migration `011_tasks.sql` adds `tasks` with text, status, priority, due_at,
  created_at (database-set) and a `notified_at` so a deadline is reminded once.
- `TasksRepository` is identity-scoped for writes and widened for reads, the
  same rule notes and the other personal plugins follow.
- `TodoPlugin` is web-only with a page, renders the board from the plugin's
  own description, and runs an hourly worker that reminds about deadlines
  through the notification layer — once per deadline, to the linked Telegram
  chat; an unpaired account is simply not reminded.
- The board and its inline editing are a new painter in `_plugin_page.html`;
  the plugin supplies only the description, so the platform knows nothing
  about tasks.

### Result
A page at `/todo` where a growing pile stays a board, moves through three
columns, sorts by priority, deadline or creation, and nudges about deadlines.
832 tests pass.

## 2026-10-23

### Decision
Show the console link in the menu to a guest too

### Reason
The menu hid the console from a guest on the grounds that its pages answer a
stranger with a login form, and a link into a wall is worse than no link. But
that also hid the way in: a visitor reading `/about` or `/project` had
"Демонстрация" and no "Платформа", so the door to the real thing was off the
menu entirely.

The wall is not the link's fault — it is what the console already does, and
everyone who reaches it either has a session or is shown the sign-in form.
Showing "Платформа" to a guest sends them to that form, which is where they
were invited anyway. Hiding it only made the front door hard to find.

### How it is done
- `nav()` now always leads with "Платформа" -> `/`, for a guest and an account
  alike, and "Демонстрация" follows for everyone. The plugin pages still point
  a guest at their public copies.

### Result
The console is reachable from the menu on every page, and a guest who follows
it lands on the sign-in form rather than a missing link. 837 tests pass.

## 2026-10-24

### Decision
Redesign the public pages as a dark technical portfolio, with self-hosted fonts

### Reason
The public pages read as a plain document on a dark minimal palette, and the
owner wanted a look that catches a guest the way a design-studio portfolio
does — large type, decorative rings, numbered project tiles that fill with
colour on hover. The chosen direction was a near-black base with a blue, lime
and coral accent set, mono labels and a grotesque for reading.

The typefaces are self-hosted rather than pulled from Google Fonts. A font
request to an external host leaks every visitor's arrival to that host, which
is the same reason the visit log stores no address — the project does not
collect a reader by default. Self-hosting also keeps the page whole when the
font host is unreachable. This is the first font asset in the repository, but
not the first static asset: the preview image already broke the "no files"
habit, and the fonts follow the same route.

The console and plugin pages keep their existing look. They are a working
tool, read for density, and "catching the eye" is not their job; the redesign
is scoped to the public documents.

### How it is done
- The fonts (JetBrains Mono for labels and numbers, Manrope for text and
  headings, both with cyrillic) are downloaded as woff2 into `app/web/fonts/`
  with a generated `fonts.css`, and served by a `/fonts/{name}` route beside
  the favicon and preview image, guarded against path traversal.
- `_page_styles.html` carries the new palette and the hero, orbit, project-tile
  and section styles; `about.html` is recomposed around them.

### Result
`/about` reads as a dark portfolio with a large headline, orbit rings and five
numbered project tiles. 837 tests pass.

## 2026-10-26

### Decision
Make the public pages usable on a phone, and fix the plugin pages' small
behaviour gaps, without touching the "sell to HR" copy

### Reason
A review from a fresh outside reader found the design coherent on desktop but
broken at 390 px, and the owner confirmed it against the live pages: the hero
chart overlapped the headline, the cards shrank, and the architecture diagram
was unreadable. On top of that the owner named three small defects in the
working plugin pages rather than the public ones.

The scope was deliberately split: adaptivity and bugs now, the HR copy (role
and stack on the first screen, three or four "task → my part → measurable
result" cases, a downloadable CV) later, once the owner has gathered the real
numbers. CV and résumé are skipped on purpose for now — HR already arrives
from the job board through the owner's résumé, so a download button would
duplicate it.

### How it is done

- The hero chart (`/about`) runs in four seconds instead of nine; the motion
  is SMIL with `keyTimes` already in fractions, so the timing scales by the
  `dur` alone.
- The project cards drop their `↗` arrow, which looked clickable and led
  nowhere; the grid's fourth column goes with it.
- A narrow screen (≤ 640 px) drops the chart into the flow below the headline
  instead of absoluting it beside it, hides the decorative orbit rings, and
  collapses the cards to one column.
- The architecture diagram scrolls horizontally on a phone rather than
  squeezing the whole `viewBox` into 390 px, which would shrink its labels past
  reading.
- The plugin page's `main` gains `margin: 0 auto`; `max-width: 76rem` alone
  pinned the block to the left on a wide window, which is what the owner saw as
  "shrunk and not filling the page" on Windows.
- The menu closes on a click outside it via a CSP-nonce-guarded inline script;
  a native `<details>` has no such gesture.
- A form row submits on Enter (it is a `<div>`, so there was no implicit
  submit), and a date field opens its calendar on a plain click through
  `showPicker()`, because on Chrome for Windows only the field's icon did.

### Result
The five changes land in `app/web/pages.py`, `_page_styles.html`,
`_plugin_page.html`, `about.html` and `project.html`. 837 tests pass; the
public pages were checked at 390 px and 1440 px through headless screenshots
read by a vision agent. The HR copy and the measurable case studies stay a
separate, future sprint. One piece of unrelated dead CSS (`.viz-fav-bg`, left
over from the earlier favicon mark) is noted but left alone.

## 2026-10-27

### Decision
Replace the invite code with a single `SIGNUP_OPEN` flag

### Reason
The owner wants to test whether guests actually arrive and register, so an
invite code standing between the internet and an account no longer serves
anything. The code played two roles at once — it turned the feature on (empty
meant no `/signup` page at all) and it was the secret someone had to type. Once
registration is meant to be open, the second role disappears and the first
should be an explicit on/off rather than "is there a secret set".

The flag keeps the default fail-closed: a deployment that never sets it has no
sign-up page, no link on the login form, and `/signup` answers 404 — the same
behaviour an unset invite code gave, but now a deliberate choice.

### How it is done

- `Config.SIGNUP_INVITE_CODE` becomes `Config.SIGNUP_OPEN`, parsed strictly to a
  boolean (`true` / `1` / `yes`; anything else and the unset default are off).
- `signup_enabled()` reads that flag. `signup_allowed()` is gone, along with its
  empty-string / `compare_digest` guard — with no secret to compare there is no
  empty-string edge case to defend against.
- `_signup_submit` drops the `invite` field and the `signup_allowed(invite)`
  check; the form template loses the invite input, and the username field takes
  the autofocus.
- The per-address rate limit on `/signup` stays unchanged: with no invite gate,
  it is the only brake against a bot filling the table.

### Result
`/signup` asks for a username and a password and nothing else; whether it exists
at all is one flag read once. 836 tests pass — the invite-focused tests were
replaced by flag-on/flag-off tests, and one placeholder test that relied on a
failed invite to render the error branch now uses an invalid username instead.
The public `/about` and `/project` pages never mentioned the invite code, so
their copy is untouched (their "no registration needed" note for the demo stays
true). The invite-code framing was rewritten in `PROJECT_STATE.md`,
`AI_CONTEXT.md` and `DEPLOYMENT.md`; the 2026-10-06 decision that introduced it
stays as history.

## 2026-10-27

### Decision
Publish the todo board on the demonstration with its own invented seed

### Reason
The demonstration's "What to look at" block lists the plugins a visitor can
open without an account, and it showed expenses and applications but not tasks,
even though the kanban board is the most visual page of the three. Nothing was
blocking it — the plugin simply had not asked to be published (`demo` defaults
off) and had no seed. A visitor who opened an empty board would read "Пусто"
three times, which is a poor demonstration of the one page that exists to show
a pile being worked.

### How it is done

- `TodoPlugin` sets `demo = True` and gains a `seed_demo` that writes seven
  invented tasks spread across the three columns, with mixed priorities and one
  deadline yesterday so the overdue marker is what the visitor sees, not what
  the prose has to describe. Nothing is dated beyond tomorrow.
- `TasksRepository.add` takes an optional `status` (default `todo`), so the seed
  can place a task in `doing` or `done` directly rather than adding everything to
  one column and shuffling by hand afterwards.
- A `TestsSeed` class in `tests/test_demo_seed.py` asserts the seed fills the
  namespace, reaches all three columns, marks one card overdue and leaves no
  empty text.

### Result
The landing's cards now include "Задачи" alongside "Расходы" and "Отклики", and
`/demo/todo` opens a board already populated. 840 tests pass. The `description`
still stays a one-line plain string so the landing card reads as the others do.

## 2026-10-27

### Decision
Give the Telegram bot its command set as buttons and a native menu

### Reason
The bot only parsed text, so a person who had never used it had to know both
the command names and their arguments before the first message. The owner's
question was less "what buttons" than "the user may not know what arguments
exist, how many, and what each means" — which is the real problem a keyboard
has to answer, and can only answer partially.

A permanent `ReplyKeyboardMarkup` button still sends its own text and cannot
ask for an argument, so a command with arguments cannot be a working button:
tapping `/add` would send the bare command straight into its "Usage" error. The
split therefore follows the one axis that decides whether a button works — does
the command take an argument.

### How it is done

- `PluginManager.bot_commands()` builds the native "/" menu, one entry per chat
  command (web-only plugins skipped), and `menu_keyboard()` builds the permanent
  button row from the argument-less commands only, two to a row. Both draw from
  the same `commands` / `command_args` declarations, so nothing is listed twice
  by hand.
- `main.py` registers the native menu with `bot.set_my_commands(...)` once, at
  startup, before polling.
- The router answers `/start` with a greet and the button row, and attaches the
  row to every other answer so the buttons stay under the input.

### Result
A reader can tap `/notes`, `/reminders`, `/paste`, `/plugins`, `/help` — the
commands that need no input — and get a result; the commands that need input
stay in the "/" menu where their description names the form. Two transport
surfaces now come from one source, the way the web console's chips and the
plugin pages already do. 840 tests pass. The step-back one: a command needing an
argument is not a button at all, which is the honest limit of a keyboard; the
follow-up (a step-by-step dialogue that asks for the argument) is a separate,
larger piece.

## 2026-10-27

### Decision
Drive the argument-bearing commands through a step-by-step flow, and group the
buttons so they are not one undifferentiated row

### Reason
The first keyboard pass put the argument-less commands on buttons and left the
argument-bearing ones in the "/" menu, on the reasoning that a button cannot ask
for an argument. The owner pushed back where a reader actually trips: a new
user must first think to type "/", then read a description, and only after
sending sees the input hint as a reply — and every such hint is a message that
clutters the chat. Two needs followed: show the commands without the "/", and
show the argument hint without sending anything.

A keyboard cannot do the second on its own, and the three raw groups — "commands
with arguments", "output", "help" — split the buttons by whether they write or
read, which is the axis a reader already thinks in. The buffer is left off the
buttons on purpose: anyone with Telegram already has saved messages.

### How it is done

- A short FSM (`app/bot/menu.py`, a `StatesGroup` with one state per step) drives
  the argument-bearing commands: tapping "Заметка" or "Напоминание" moves the
  chat into a waiting state, and the next plain message is taken as the argument
  — the running hint lives in `input_field_placeholder` (the grey prompt in the
  input box), not in a reply.
- The menu lives in `app/bot/` beside the bot, not in a plugin: it gathers
  arguments and hands them to `PluginManager.execute`, so the plugins keep their
  transport-free `execute` and nothing in business logic learns about buttons.
- `create_dispatcher` gains `MemoryStorage`, because the FSM needs somewhere to
  keep its state; in-memory, so an unfinished entry resets on a restart and is
  worth nothing persisted.

### Result
A reader reaches "add a note" or "set a reminder" without typing "/", gets the
argument asked for in the input box itself, and sees no dead-end hint messages.
The three groups keep the keyboard short; the buffer stays out of it. 850 tests
pass — the flow is unit-checked on the keyboards and exercised end to end
against a fake bot, which recorded exactly `/add <text>` and
`/remind <minutes> <text>` for the two taps. The trade is the first per-user
state in the bot and a state store that does not survive a restart, both
accepted for a personal bot and revisitable (persistent FSM storage) if the bot
ever grows a paying audience.

## 2026-10-30

### Decision
Replace the `/about` hero SVG with a canvas animation served as a script, and
keep the working rules in one tracked `CLAUDE.md`

### Reason
The SMIL chart moved a few dozen hand-placed elements and labelled them "Набор
1", which said nothing about the work. Scattered tickets settling into a report
need over a thousand moving points, which SMIL cannot carry. Separately, the
rules lived in three untracked files that had drifted: the ban on pushing without
a command sat in one, the deploy proof in another, and a clean checkout failed a
test because the page named a file the repository did not hold.

### How it is done

- `app/web/about_hero.js` draws 1 320 points, one per ticket, into five service
  lanes and then an on-time report. Position is a pure function of time.
- It is a file at `/about-hero.js`, because the CSP allows scripts from this
  origin and the page carries no nonce.
- The figures are invented and the page says so. They are hardcoded beside the
  counts, which is acceptable for one fixed example.
- A reduced-motion visitor gets the finished report and a replay button, which is
  hidden until the script runs. The owner's own machine has reduced motion on.
- `CLAUDE.md` holds the rules and the release order. The server address and
  credentials stay out of it, because the repository is public.

### Result
The hero shows the owner's actual subject and ends on a finding rather than on a
shape. It now depends on a script, so a visitor without JavaScript sees an empty
area. The hero no longer sits beside the headline below 980px. 852 tests pass.

## 2026-10-30

### Decision
Play the `/about` hero regardless of `prefers-reduced-motion`, and start its clock
on the first painted frame

### Reason
The owner opened the page on a managed Windows laptop and saw only the last
frame. Such machines commonly report reduced motion by policy, not by the reader's
choice, so the visitors most likely to read this page lose the one thing it
shows. This reverses the reduced-motion branch of the previous entry.

### How it is done

- `about_hero.js` no longer checks the media query. The run is one pass of about
  five seconds with no flashing, which is the accepted cost, and the older SMIL
  hero ignored the flag too.
- `started` is set by the first `tick`, because a tab opened in the background
  gets no frames and would otherwise wake up already past the end.

### Result
Every visitor sees the animation from its start. A reader who asked for reduced
motion sees it too, and that is a deliberate trade.

## 2026-10-30

### Decision
Run ruff and pytest in the deploy workflow, and answer 404 to an address nothing
serves, for a guest as well

### Reason
Nothing stood between a push to `main` and the server except a local habit. The
guest redirect to `/login` told a reader, and a crawler, that every address
exists.

### How it is done

- `deploy` now `needs: test`, a job with a throwaway PostgreSQL service. It uses
  no third-party action, `actions/checkout` included, in keeping with the file.
- A failed run leaves the commit in `main` and the server on the old one. A rerun
  from the Actions page is the way to deploy after a fix.
- `test_no_placeholder_reaches_the_browser` failed at random on a `__` inside a
  CSP nonce, which would now block a deploy, so it matches the placeholder shape.
- `_authenticate` lets a request through when routing found nothing. `/admin` and
  other real paths still redirect a guest, so a guest can tell which paths exist.
  The repository is public, so that discloses nothing new.

### Result
A commit that fails lint or tests no longer reaches the server, and a mistyped
address reads as missing. A deploy now takes as long as the suite does.

## 2026-10-30

### Decision
Keep the agent's own configuration out of the repository

### Reason
`CLAUDE.md` and `.claude/` are local development setup. Tracking them puts one
machine's arrangement in a public project, and every edit to them would deploy.
This reverses the tracked `CLAUDE.md` of the entries above.

### How it is done

- Both are listed in `.git/info/exclude` and removed from the index.
- The project page no longer names the rules file, because a page test requires
  every named file to exist in a clean checkout.

### Result
Changing the agent's setup no longer touches git or the server. The rules are not
readable from the repository, and a clean checkout has none of them.

## 2026-10-30

### Decision
Give a missing address a page of its own, and show the architecture on a phone as
a list instead of a sideways scroll

### Reason
A plain 404 was the one bare page on the public site, and the closed
administration had its own body, so the two answers could be told apart. The
diagram's sideways scroll, accepted earlier as a deliberate trade, hid most of
the drawing on the width recruiters read on.

### How it is done

- `render_not_found` serves `not_found.html` from `_authenticate` and from the
  admin guard, with no navigation, so both answers are byte for byte the same.
- Below 640px the SVG is hidden and `.diagram-flow` carries the same chain.

### Result
A mistyped address offers a way onwards. The list repeats the diagram's content,
so a change to the architecture now has two places to update.

## 2026-10-31

### Decision
Let a reader run fixed scenarios on `/project` and watch their real path, without
any of them sending a message

### Reason
One button lighting the same boxes was worth one click, and per-stage timings
read as zero. Paths that actually differ show what the architecture means:
two transports into one core, pages that skip the Dispatcher, a refusal.

### How it is done

- `TRACE_SCENARIOS` is a closed list, so the route takes no input worth abusing.
  It is limited to 30 requests a minute per address.
- The reminder scenario reads the reminders and stops short of delivery. A
  stranger has no chat, and a public button must not reach the owner's.
- The brief lens is the default when the script runs, and without it the whole
  page shows. Scripts are revalidated, because a page and an old script clash.

### Result
The diagram rewards a second click. The Notifications stage is an illustration,
which is the one place the picture is not the running code.

## 2026-10-31

### Decision
Give each reading depth on `/project` its own text, and keep the page to what
the platform does

### Reason
The brief lens was the engineering page minus three blocks, so a visitor still
met `NUMERIC` and `PersonResolver`, and an engineer got little on how the system
is built. The page also claimed things the code does not do: every feature in
both channels, and plugins that never see the transport.

The page presents the work, so its closing list of gaps is gone. What is
outstanding stays in `PROJECT_STATE.md`, and the page links there.

### How it is done

- Cards and the opening section carry a `.lens-brief` and a `.lens-deep` version.
  Without the script only the engineering text shows, so nothing appears twice.
- The diagram stays in both depths because running a scenario is the strongest
  thing on the page. Its box now says `PluginManager`, since no Dispatcher of ours
  exists.
- The engineering text shows briefly before the script applies the lens. That
  is accepted: fixing it needs an inline script and a nonce for one flash.

### Result
Each depth reads for its own reader, and a test keeps every card in both.

## 2026-10-31

### Decision
Add an optional light theme behind a button, with dark as the default and the
system theme not followed

### Reason
The dark look is the face of the site, so a visitor should not lose it because
of an operating system setting. A reader who wants light can have it.

### How it is done

- One light palette in `_theme.html` overrides the page palettes by selector
  weight, so the dark ones stay untouched in their stylesheets.
- The `_nonce` middleware adds that block to every page with a head, the 404
  included. It is the one place all of them pass through.
- The script is inline rather than a file: it has to run before the first paint,
  and a blocking `no-cache` file would add a request ahead of every page.
- A 404 now carries a nonce, so a closed address and a missing one match apart
  from it. It is random per response and says nothing about either.
- Hover fills keep their colours in both themes, because their text is dark
  either way. The hero mark on `/project` stays dark as a logo.

### Result
Light is one click on every page and arrives without a dark flash.

## 2026-10-31

### Decision
Make the résumé printable from `/about`, with copied contacts, a shared link and
JSON-LD, rather than keeping a PDF in the repository

### Reason
A recruiter needs a file and a way to pass the page on. A stored PDF would drift
from the page, while a print stylesheet cannot.

### How it is done

- The button calls `window.print()`, so the reader saves the PDF themself. The
  page goes to two A4 pages, black on white in either theme.
- The contact section is replaced in print by one line under the headline. The
  site address comes from the page, because the host is not in the repository.
- Structured data is a JSON-LD block in the head: a Person on `/about` and
  SoftwareSourceCode on `/project`. It is a data block, so the CSP does not apply.
- `sameAs` names Telegram only. The repository does not identify a person, and
  the profile link is ruled out by the rule that GitHub links go to the repository.

### Result
The page is its own résumé. In-app browsers may ignore `window.print()`; there the
button does nothing, and that is accepted because the page itself still reads.

## 2026-11-01

### Decision
Add four decorative animations with no library: a circular theme change, counted
figures on `/about`, blocks rising in on scroll, and a sliding lens plate

### Reason
The site is the portfolio, so how it feels counts. Every effect fits in a few
lines of CSS or script, and a library would be more than the effects themselves.

### How it is done

- The circle is a View Transition with a clipped new image. Its easing is linear
  with a duration from the radius: an eased curve crawled, then crossed most of
  the page in a few frames.
- Figures stay final in the markup and change only when fully on screen, so the
  page without the script and the printout are correct.
- Rising blocks use a scroll timeline under `@media screen`. A browser without it
  shows them at once.

### Result
The motion is decoration only: without it nothing is lost.

## 2026-11-01

### Decision
Animate the changes a reader causes: the reading depths, a moved kanban card and
a copied contact

### Reason
The depth switch jumped, a moved card vanished from one column and appeared in
another, and the text-only copy confirmation was easy to miss.

### How it is done

- The depths and the board use View Transitions. Each card has its own name, so
  the browser flies it between positions with no layout code here.
- The switcher takes its own layer during the fade, or the plate would fade
  rather than slide.
- Editing an opened card redraws without a transition, because fields fading
  under somebody's typing would be worse than no animation.

### Result
Page height still changes at once on a depth switch; only the picture is smoothed.

## 2026-11-02

### Decision
Add an anonymous guest book to the public pages, kept in the database and sent
to the owner's Telegram

### Reason
The owner wants to hear from early readers now. Telegram alone would lose a
note whenever a send fails; the admin page alone would mean nobody knows a note
arrived.

### How it is done

- Not a plugin. It is a public form and not a command, and like the admin area
  it belongs to the deployment rather than to one person's data.
- Only the text and the page are kept: no contact field, no address.
- The send runs after the answer, so a slow Bot API never holds the visitor.
- The trap field is called `trap`, not `website`: autofill knows the second
  name and would drop a real person's note.

### Result
The button is a footer link for now. If nobody writes, it moves somewhere more
visible.

## 2026-11-02

### Decision
Send each scheduled backup off the host as a gpg-encrypted file to the
administrators' Telegram chats

### Reason
The dumps sat on the same disk as the database. The bot already reaches the
owner, a dump is a few hundred kilobytes against a 50 MB limit for a bot's
file, and a chat keeps every copy with its date: no new account, key or
dependency. Object storage would cost an account and credentials on the host
for the same result at this size.

### How it is done

- Symmetric gpg with a passphrase from `BACKUP_PASSPHRASE`, because a chat is
  not end-to-end encrypted and the dump holds notes and password hashes.
- The passphrase reaches gpg on stdin, never the command line. gpg gets a
  throwaway home and `--no-symkey-cache`, so nothing stays with the agent.
- A failed copy fails the run without touching the local dump.

### Result
Losing the server no longer loses the data. Revisit when a dump nears the bot's
file limit.

## 2026-11-02

### Decision
Send the administrators a morning SSH digest from a root timer, through a new
`app.manage notify-admins` command

### Reason
The host faced about fourteen thousand SSH attempts a day and nobody saw it
until a manual check. A daily message makes an unexpected successful login,
the one line that matters, visible the next morning.

### How it is done

- The journal and fail2ban answer only to root, so the collector runs as root
  and the send runs as `automation`, which already holds the bot token.
  `automation` is still kept out of `systemd-journal`.
- The root script is copied to `/usr/local/sbin` by hand, not run from the
  checkout: `automation` owns the checkout, and a root job running a file that
  user can rewrite would be a way from the application to root.
- `notify-admins` is generic on purpose, for the next host job that needs to
  reach the owner.

### Result
A change to the script reaches the host only when someone installs it again.
That is the cost of the separation and is written next to the install line.

## 2026-11-02

### Decision
Audit dependencies in CI from the lock file, and let Dependabot propose
updates weekly

### Reason
The manual audit in the release rule, `pip-audit --path .venv`, turned out to
audit zero packages and always pass. Seven direct dependencies had fallen
behind with nobody told.

### How it is done

- `uv export --frozen` writes the locked set with hashes and `pip-audit
  --disable-pip --strict` checks it, pinned to one pip-audit version. A
  finding fails the test job, so it also stops the deploy.
- The workflow now runs on pull requests too, without the deploy job, so a
  Dependabot pull request is tested before anyone merges it.
- Minor and patch updates come grouped in one pull request; a major version
  comes alone, because that is the one to read.

### Result
A new advisory can block an unrelated deploy until the package is updated.
That is intended: shipping a known vulnerability should take a decision.

## 2026-11-03

### Decision
Tell visitors apart with a daily salted hash, a device label and a bot flag,
and show the log as sessions; still keep no address

### Reason
The visit log said only that somebody came. Two rows a minute apart could not
be told to be one person or two, and link previews from messengers looked like
readers. The owner wants to see what a recruiter from hh actually read.

### How it is done

- The hash is SHA-256 over a salt, the address and the browser string, cut to
  12 hex characters. The salt is random, one per UTC day, and deleted when the
  next day's is made, so the hash cannot be recomputed from an address later
  and does not follow anybody across days. No cookie, so no consent banner.
  This is the approach of Plausible and Fathom.
- The browser string becomes a label ("iPhone · Safari") and a bot flag by a
  few substring rules, with no dependency. Telegram's in-app browser stays a
  person; its link preview is a bot.
- `?from=` keeps a short lowercase tag only; anything else is dropped.
- City from the address was offered and declined: it needs a database file
  and monthly updates for little gain.

### Result
Rows from before v0.74.0 carry none of this and appear only in the plain log.
A visitor coming back the next day is a new hash, which is the privacy
property, not a bug.

## 2026-11-03

### Decision
Move runtime switches into a `settings` table managed from the admin area, and
keep the application's errors in its own table

### Reason
Turning registration on, changing a limit or pausing the site meant SSH, an
edit to `.env` and a restart. The owner wants these from the browser. The
errors were only in the journal, which the service user cannot read by design.

### How it is done

- A key missing from `settings` means the default, so an empty table behaves
  as before and `.env` keeps working as the starting value.
- The settings are cached in memory and survive an unreadable database by
  keeping the last values, so a database outage does not also switch every
  plugin back on or drop maintenance.
- Errors go to `app_errors` through a logging handler capped at 500 rows,
  instead of giving the service user journal access.
- Maintenance leaves the sign-in and the admin area open, or nobody could
  switch it off.

### Result
The Telegram "/" menu is set once at start, so it still lists a plugin that
was switched off until the next restart; the command itself answers that it
is off. Announcements reach linked web accounts only.

## 2026-11-06

### Decision
Offer a step back on a task card, and move week-old finished tasks to an
archive screen

### Reason
The card used to offer only the forward arrow, on the view that a backwards
step is an edit rather than a glance. In use it left a task finished by
mistake with no way back short of deleting it. The owner asked for the back
step. The "done" column grew without end, which is what the archive answers.

### How it is done

- A card carries a back and a forward move, each within `TRANSITIONS`.
- `done_at` is set on reaching `done` and cleared on leaving it. Tasks done
  before the column existed take their creation time.
- A repeating task adds its next copy once, guarded by `repeated`, so moving
  it out of `done` and back does not make a second.

### Result
The board shows a week of finished work; older tasks are one button away.


## 2026-11-06

### Decision
Pick the version number by what changed for the user

### Reason
Versions were raised by habit, a patch for a fix and a minor for a feature,
with nothing written down to settle a mixed or doubtful case.

### How it is done

- Patch (`0.77.1`): nothing new for the user. A bug fix, data included; a
  small change of look or wording; docs, dependencies, CI, deploy scripts or
  tests only; no migration, or one that only repairs data.
- Minor (`0.78.0`): something new or a changed behaviour. A feature, page,
  action, command, setting or plugin; a migration that adds a table or a
  column; a changed public contract (route, plugin interface, configuration
  key). While the version is 0.x a breaking change is a minor too.
- A push holding both takes the larger step.
- `1.0.0` is a promise of stability rather than an amount of work, and after
  it a breaking change of a contract is `2.0.0`. It comes when all of these
  hold: a month of the owner's real spending and tasks with no data lost; a
  safe deploy (a post-deploy check of `/health` and the plugin scenarios,
  rollback by one command, a tested restore from backup); an uptime monitor
  that tells the owner the site is down; the plugin interface, routes and
  configuration keys described and frozen; the public pages' copy finished.

### Result
The release's version step follows this rule.

## 2026-11-06

### Decision
Add an event bus to the core and a rules plugin on top of it

### Reason
The owner wants automations a user assembles without code, so the platform's
name means something. Plugins had no way to learn what another one did.

### How it is done

- The core gains `EventBus`; the manager hands it to every plugin. Plugins
  declare their events and actions and publish after a change; the core
  knows none of them.
- Rules are rows in `rules`, not code. A new block is a declaration in a
  plugin.
- Actions go through the plugin's own checks and guest caps, the same ones
  its page uses.
- Each action carries the chain of rules that led to it: a rule already in
  the chain is skipped and a chain stops at three, so two rules cannot feed
  each other for ever.
- Handlers run inside the request that raised the event, so the page shows
  what a rule made; a failing handler is logged and does not fail the page.

### Result
Four events and three actions in the first version. A Telegram message
waits on the network inside the request that triggered it.

## 2026-11-07

### Decision
Replace the clipboard with snippets that travel as files and code blocks

### Reason
The owner moves SQL between devices through the bot. Telegram cuts a message
at 4,096 characters, and its client turns `||`, `**` and `~~` into formatting
before the bot sees the text, so a query arrived broken. The clipboard was
not used otherwise.

### How it is done

- Text goes in through a web form or a file sent to the bot, and comes out
  through the page, a code block or a file. Nothing passes through a
  Telegram parse mode: the code block is a `pre` entity.
- A file is refused on its declared size before it is downloaded and on its
  real size after; NUL bytes and anything that is not UTF-8 are refused, and
  a file name is cut to its base name and to safe characters on the way out.
- The `clipboard` table is kept: dropping data cannot be undone.

### Result
`/copy` and `/paste` are gone from the bot and the help.

## 2026-11-07

### Decision
Keep short Telegram outages out of the admin area's error list

### Reason
The owner read four "Failed to fetch updates - Bad Gateway" records as a
recurring fault. They were one minute of Telegram answering 502, which
aiogram retried until it reconnected on its own; in ten days there were two
such episodes and no other errors.

### How it is done

- The error log handler holds polling failures back and stores one record
  only when they keep coming for five minutes.
- A gap of more than a minute between failures counts as a recovery, since
  aiogram retries within seconds while the outage lasts.
- The service journal is untouched.

### Result
The list shows what needs a look: an outage that does not end by itself.

## 2026-11-07

### Decision
Install security fixes without waiting for the owner, and speak only when
that fails

### Reason
The owner put security updates first, given reports of models finding holes
in the Linux kernel and common software. The host already installed Ubuntu's
security updates daily, but a new kernel waited for a reboot nobody made,
Livepatch was off and Caddy, from its own repository, was two releases
behind. Python dependencies were audited only on a push.

### How it is done

- Livepatch through a free Ubuntu Pro subscription patches the kernel without
  a reboot; an automatic reboot at 04:00 Moscow time covers what it cannot.
- Caddy's repository joins the automatic updates.
- Once a day is enough, by the owner's choice; the check runs after it.
- A daily check writes to the administrators only on a failed run, errors in
  its log, security updates left pending, a reboot waiting over a day or
  Livepatch not enabled. No message on a normal day: the owner wants no
  digests.
- CI audits the locked dependencies every day, and Dependabot opens security
  pull requests as soon as an advisory appears.

### Result
A fix reaches the host within a day, the kernel within hours through
Livepatch, and silence means it worked.


## 2026-11-07

### Decision
Keep background workers alive after a failed pass, and answer the user when a
bot handler fails

### Reason
An audit found that the reminders and todo workers had no guard around their
pass: one database error ended the task, and reminders stopped silently until
a restart. The button flow in `app/bot/menu.py` caught every exception and sent
its text to the chat, which could carry driver or SQL details, and nothing
logged it.

### How it is done

- Each worker pass sits in `try/except Exception`; cancellation still stops
  the task. The reminders worker, polling every 30 seconds, logs the traceback
  only when the error changes and a warning when a pass succeeds again, so an
  outage does not fill `app_errors` (500 rows) within hours. The todo worker
  polls hourly and logs every failure.
- Bot handlers catch only `CommandError`. Anything else reaches the
  dispatcher's error handler, which logs it and replies with a fixed text.
- The accent buttons take `--bg` as their text colour and inputs take
  `--muted` as their border, both checked by a test for the sign-in and page
  stylesheets.

Left for later, from the same review: a shared periodic-task helper on
`BasePlugin` (three workers now copy the start, stop and guard code); an
`--on-accent` token instead of reusing `--bg`; underlining links by default
rather than for `p`, `li` and `footer`; one helper for the JSON-object body
check, now in three handlers; and logging a reminder's failed delivery once per
outage rather than on every pass.

### Result
A database blip delays reminders by one poll instead of stopping them, and a
bot user sees a short apology instead of an exception or silence.

## 2026-11-07

### Decision
Plugins declare their tables; the web layer reads them by discovering plugin
classes, not from the registered `PluginManager`

### Reason
`DEMO_TABLES` in `demo.py` and the status-page list in `admin.py` were the
core knowing plugin internals, and the status list had already drifted: tasks,
incomes and rules were never counted. The registered manager looks like the
natural source, but the nightly `manage.py prune-guests` runs without the bot and
builds an empty manager, so a manager-based list would make the cleanup
silently delete nothing. Discovery from `app/plugins` works in both processes
and also cleans the guests of a plugin switched off in the admin area.

### How it is done
- `BasePlugin.tables` is `{table: label}`.
- `app/plugins/tables.py` imports every module in `app/plugins` once and reads
  the direct subclasses of `BasePlugin`; `data_tables()` and `demo_tables()`
  derive from that.
- `TestPluginTables` fails when a table in the schema has neither a plugin
  owner nor a place in the test's core list.

### Result
v0.81.0. A plugin that inherits from another plugin would be missed by
`__subclasses__`; none does.

## 2026-11-08

### Decision
Edits and deletes span a linked web + Telegram pair; new records do not

### Reason
"Reads widen across a linked pair, writes do not" (2026-10) left the owner
looking at a task created in Telegram that the web page refused to change with
"Задача не найдена". It was also inconsistent already: notes, snippets, rules
and categories were deleted and renamed across the pair. A pair is one person,
so a record they can see is a record they can change.

### How it is done
- Task, expense, income and application mutators take an identity or a tuple
  of identities and match `user_id = ANY(...)`; the plugins pass
  `_readable_as(identity)`, the same set their reads use.
- Creation still stores the creating identity, so unlinking takes effect at
  once and the record keeps saying where it was written.
- Reminders stay per identity: their list never widened.
- An edited expense must keep a category of its own owner: the category
  report joins on `e.user_id = c.user_id`, so a Telegram expense filed under
  a web category would vanish from that category's totals.

### Result
v0.82.0. `tests/test_linked_pair_writes.py`: a chat's task is edited and
deleted from the web, an application's stage moved, an income removed; a
stranger is still refused.

### Decision
Check every deploy on the host, from the same plugin list the service uses

### Reason
A green deploy job only meant the restart command returned. The owner wanted a
check that cannot quietly stop covering a plugin added later.

### How it is done
- `deploy.sh` runs `python -m app.manage verify` after the restart and exits
  with its status after printing the journal.
- Plugin registration moved from `main()` into `app.main.build_manager`, which
  the check calls too. A test compares it with the plugin classes found in
  `app/plugins`, and another requires each plugin without a page to declare a
  read-only `check` command.
- In-process plugin checks run against the production database as
  `web:guest:verify`, which the nightly guest cleanup removes.
- No rollback: that is a separate item.

### Result
v0.82.0. Tests run the whole check against a test server: a healthy one
passes, a broken plugin and an unreachable service fail.

### Decision
Lay plugin pages out for phones with one media block, and make the site
installable without a service worker

### Reason
On a 375px screen nothing overflowed, but the pages were awkward to use: a
three-row header, half-width fields, 13px inputs that make iOS zoom, 30px
buttons, bar charts squeezed to a sliver and a table that scrolled sideways.
The owner wanted a PWA only once the phone layout was right.

### How it is done
- One `@media (max-width: 40rem)` block in `_plugin_page.html`; the desktop
  rules are untouched. Tables become cards with `td::before` labels from
  `data-label`, rather than a second phone-only renderer.
- The header hides "Вы вошли как" on narrow screens so menu, theme and sign-out
  fit one row.
- `manifest.webmanifest` and the icons are static files in `app/web`, public
  like the favicon, linked from `_theme.html`, which the CSP middleware puts in
  every page's head. Icons are a full-bleed square with the mark at 72% so the
  maskable crop keeps it; rendered from `app-icon.svg` with `sips`.
- No service worker: everything the app shows comes from the server, so an
  offline shell would only show an error more slowly.

### Result
v0.83.0. Checked at 375px on the local stand: no horizontal scroll, the
desktop layout unchanged. Tests cover the manifest, its icons and the link.

### Decision
Translate the public pages through locale files and `/en/` addresses, and
keep a new language admin-only until it is checked

### Reason
The owner wanted an English /about without a hard-coded second copy. A cookie
switch on one address was rejected: a crawler never sees the second language,
a shared link opens in the recipient's language, and there is no direct link to
the English résumé. Before English goes public the owner wants to check it.

### How it is done
- One template per page with `{{key}}` markers, one JSON file per language;
  a test fails when the languages' keys differ or a template uses a missing
  key.
- `/en/about` and `/en/project` share the handler with the Russian pages; the
  menu, the signed-in block, structured data, the experience line and the
  share tags follow the page language. Plugin pages stay Russian and are left
  out of the English menu.
- Script strings are a JSON data block in the head, chosen by the page's
  `<html lang>`, so every script has one source and no fallback copies.
- `i18n.RELEASED` is the switch: other languages answer 404 to anyone but an
  administrator and are not advertised anywhere.

### Result
v0.84.0. English is reachable by administrators only.


## 2026-11-08

### Decision
Fetch a saved link's title from the server, behind a public-address guard

### Reason
The owner wanted titles filled in without typing them. Fetching makes the
server request any address a chat user sends, and the bot is open to anyone,
so the request must not reach the host itself or its network.

### How it is done
- The connector uses a resolver that keeps only global addresses (IPv4-mapped,
  IPv4-compatible and NAT64 IPv6 forms count as non-global). Connections go to
  the filtered answers, so DNS rebinding has nothing to swap.
- aiohttp skips the resolver for an IP literal, so each hop also checks the
  literal host, and it checks the host as `yarl` parses it — the same parse the
  request uses. Checking `urlsplit`'s host let `１２７。０.0.1` in a redirect
  through: it is not an IP to `ipaddress`, but yarl normalizes it to
  `127.0.0.1` and connects directly. Found by the release security review.
- Ports 80 and 443 only, redirects followed by hand (four at most) and checked
  each time, 256 KB, 8 s, three fetches at a time, no proxy from the
  environment.
- The demo action route now refuses pages not marked `demo`, as the demo page
  route already did; before, a guest could act on any plugin page under a
  guest identity.

### Result
v0.85.0. Tests cover private literals, odd ports, the fullwidth host, IPv6
translation forms and the demo refusal.

## 2026-11-08

### Decision
Personal keys that can only add links, for saving without Telegram

### Reason
Telegram needs a proxy where the owner lives, so sending links to the bot is
a chore. An iPhone Shortcut can post to the site but cannot hold a session,
and the share-sheet entry for web apps does not exist on iOS.

### How it is done
- `api_keys` rows reference `users(id)` with `ON DELETE CASCADE`, not the
  username: a deleted account takes its keys along, and a later account under
  the same name does not inherit them. A disabled account's keys fail.
- The key is `ap_` plus 32 random bytes, shown once; only SHA-256 is kept
  (a fast hash is enough for a 256-bit secret), looked up by hash.
- The only route a key opens is `POST /api/links`, which saves through the
  same `accepts_links` hook the bot uses. No other route reads the header, and
  the route ignores cookies.
- The bookmarklet does not save on GET: `/links/save?url=` shows a form, and
  the POST needs the session CSRF token, so another site opening the window
  cannot plant a link. The window cannot be framed (`frame-ancestors 'none'`).

- A new password deletes the account's keys, so a key made from a stolen
  session does not outlive the password change.
- Accepted on review: the wrong-key limit turns answers into 429 but still
  looks the key up (a 256-bit key cannot be guessed at 60 tries per 10
  minutes); the bookmarklet's `?url=` reaches aiohttp's access log in the
  owner's own journal, as every request line does.

### Result
Keys and both routes are covered by tests: a missing, wrong, revoked or
disabled key, the cap, another user's revoke, throttling, body checks, the
GET that saves nothing, a forged form and escaping.

## 2026-11-09

### Decision
Deliver notifications by web push first, Telegram only as a fallback

### Reason
Telegram needs a proxy where the owner lives, so reminders and deadlines that
only reach Telegram are missed. iOS (from 16.4, home-screen apps) and macOS
browsers accept web push, and the server reaches Apple, Google and Mozilla
push services directly.

### How it is done
- pywebpush (with cryptography, py-vapid, http-ece, requests) signs and
  encrypts; chosen over a hand-written RFC 8291 implementation so that no
  crypto is ours. Sends run in a thread with a 10 s timeout.
- This reverses "installable without a service worker" (v0.83.0): `/sw.js`
  is needed to receive push. It only shows the notification and focuses or
  opens a same-origin page; it does not cache or intercept requests.
- The subscription endpoint is a URL the browser hands over and the server
  POSTs to, so only https endpoints on known push-service hosts are stored
  (`PUSH_HOSTS`, suffix match on a dot, no port or userinfo); the keys must
  decode to 65 and 16 bytes. A device belongs to the last account that
  subscribed it.
- Subscribe, unsubscribe and test are JSON posts that carry the session CSRF
  token; removing a device is a CSRF form. Without VAPID keys in `.env` the
  panel says push is not set up and delivery falls back to Telegram.
- Routing stays in `LinkedChatResolver`; plugins did not change except the
  reminder refusal and the automation action's wording.
- Found by the review before release: `urlsplit` and urllib3 read
  the host `evil.test\.fcm.googleapis.com` differently, so the host check passed
  and the request went to `evil.test`, then on through redirects. The endpoint
  now has to match a strict pattern before the host check, and sends use a
  `requests` session with `max_redirects = 0` and `trust_env = False`.
- A device is bound to the session that enabled it: signing out removes it,
  revoking sessions or setting a password removes every device, and opening
  the console re-binds the browser's subscription to whoever is signed in, so
  a shared browser stops showing the previous person's reminders.
- The p256dh key must be a valid P-256 point at subscribe time, not at send.

### Result
v0.88.0. Tests cover the endpoint filter, the device cap and ownership, the
channel (fan-out, forgetting a gone device, no keys) and the routes.

## 2026-11-09

### Decision
Reminders get a page, repeats and snooze; quiet hours hold every notification

### Reason
Push made reminders reachable, but a click opened the console, a reminder could
not repeat or be put off, and nothing stopped a message at night.

### How it is done

- A repeating reminder is one row per occurrence: delivering one inserts the
  next, so snoozing a fired occurrence moves only that row (it becomes one-off)
  and the series goes on. Same idea as repeating tasks.
- Snooze moves the row back to unsent at the new time; pressing a bot button
  twice moves it again rather than creating a copy.
- Quiet hours live in `Notifier`, not in each plugin, because the owner chose
  "all notifications": automation and feedback messages have no row to retry,
  so a held message is stored as text, url and buttons and sent later. Only
  the test push is `urgent`.
- Quiet hours are per account; a Telegram chat without a linked account has no
  setting and is never held. The window uses `DISPLAY_TIMEZONE`, like every
  other time on the site.
- Push notification actions are not used: Safari on iOS and macOS does not show
  them, so snooze is on the page the push opens.

## 2026-11-09

### Decision
Push page changes to open tabs over Server-Sent Events

### Reason
With the site open on a laptop, a Mac and the iPhone app, each kept the view
it loaded; polling every 10 s still left boards stale for seconds and raced
with actions. The owner asked for changes to show on every device in real time.

### How it is done

- SSE rather than WebSocket: data flows one way, actions stay ordinary POSTs
  with their CSRF and validation, aiohttp streams it natively and Caddy passes
  it through. No new dependency.
- An event says only "page X changed" and which tab caused it; the page asks
  for its own view as before. No data travels on the stream, so it cannot leak
  more than the page already shows, and the view code is not duplicated.
- One process holds the hub in memory. A second worker process would need a
  shared channel (Postgres LISTEN/NOTIFY); not needed now.
- Ordering is settled on the page, not the server: a refresh that started
  before an action is discarded, and a card's buttons lock while its action is
  in flight. Concurrent edits of one task from two devices are last write wins.
- iOS drops the stream of a backgrounded app; the page closes it when hidden
  and refreshes on return, so nothing depends on background delivery.


## 2026-11-10

### Decision
Update the console and admin pages live: emit from the web server, swap blocks

### Why

Admin events are emitted where `WebServer` writes (visit middleware, sign-in,
sign-up, sign-out, feedback, admin actions) and from `ErrorLogHandler`, not
inside the repositories. The repositories are also used by `app.manage`,
which runs in its own process and cannot reach the in-memory hub anyway, and
an emit in a repository would mean handing a hub to every place one is built.

The console and admin pages are server-rendered HTML, not plugin views, so
`live_page.js` refetches the page and replaces the `[data-live]` blocks that
changed instead of re-rendering from JSON. The command line and its output
are outside those blocks and survive. A block someone is typing in is skipped
until the page is reloaded, so a half-written form is never wiped.

The share target for "Поделиться" was dropped: neither iOS nor Safari nor
desktop Chrome supports it for web apps, and the iPhone Shortcut with a key
already covers saving a link.


## 2026-11-10

### Decision
Confirm admin rights with a passkey, through the `webauthn` package

### Why

One-time codes and push confirmations can be phished: a proxy page relays the
code or the person taps "yes" on a prompt they did not start. A passkey is
bound to the domain by the browser, so a look-alike site gets nothing usable.
The signature checks are done by `webauthn` (Duo Labs) rather than by hand,
because CBOR and COSE parsing is where a home-made check goes wrong.

The rights live on the session, not the account: `resolve_user` drops
`is_admin` for a session that was not opened or confirmed by a passkey. That
puts the rule in the one function every admin check already goes through.

The first key may be added from a password session, which is a window: whoever
knows the password before the owner adds a key can add theirs. It is the same
exposure as before this change and closes once a key exists; after that a new
key needs a passkey session. Losing every device is answered from the host
with `app.manage reset-passkeys`.


## 2026-11-10

### Decision
Shut out for a day an address that keeps hitting rate limits, in memory

### Why

Each limit only slows its own form; a client that walks from one to the next
keeps its allowance everywhere. Three 429s within an hour, counted at most
once a minute so that a person pressing submit on a refusal is not punished
for it, are a pattern rather than an accident.

Counted at the response, in one middleware, rather than in each limiter: any
limit added later takes part without being wired in.

Kept in memory like the limits. A deploy lifts every block, which only the
owner can trigger, and a table would be a migration and a cleanup job for a
list that holds a handful of addresses. The owner's own addresses and an
admin session are never blocked, so a typo cannot lock the owner out for a
day.


## 2026-11-10

### Decision
Count contact clicks as conversions, state live numbers on /project, and
check certificate, domain and disk from inside the app

### Why

A contact click is the only thing on the public pages that shows a reader
wanted more; recording it as a visit kind keeps it in the same session
grouping instead of a second log. There is no résumé download to count yet.

The test count is labelled "test functions" because a static count of
`def test_` is below what pytest collects with parametrization; a number
called "tests" that understates was removed once before. The live numbers
use no external request.

The expiry watch runs in the app, not in a root timer, so it ships with a
deploy and reaches admins the way every other notification does. It speaks
only when something is wrong, once a day. RDAP failing is logged rather than
sent, since a registry being slow is not the owner's problem to wake up to;
the certificate failing to answer is sent, since that is the site being down
for browsers.


## 2026-11-11

### Decision
Remind about a task on the morning of its deadline, on the display clock

### Why

The worker used to remind about any deadline inside the next 24 hours of UTC.
A deadline is a date, stored as its midnight, so a task due tomorrow was
already inside the window when it was created and the push arrived within the
hour; a task due today had its midnight behind it and was never reminded at
all.

Now the hourly pass does nothing before 09:00 in `DISPLAY_TIMEZONE` and then
reminds about tasks due that day, once. Only that day is looked at, so
deadlines that passed unreminded under the old rule are not all sent at once
after the deploy; the cost is that a day the process is down is a day whose
reminders are lost. "Today" for `due_days`, for the next copy of a repeating
task and for the overdue mark is read from the same clock, so the board and
the reminder agree on what day it is. Production must set
`DISPLAY_TIMEZONE=Europe/Moscow`; with the default `UTC` the morning is 12:00
Moscow time.

Web push is sent with `Urgency: high`. Without the header a push has normal
urgency, which Apple delivers to an iPhone when power allows: on a locked
phone that was minutes, while a Mac got the same message at once. Every
notification here is something a person asked to be told about, so none is
worth delaying.


## 2026-11-12

### Decision
Redesign the public pages and send a guest on `/` to `/about`

### Why

Three independent design reviews (impeccable, web-review, hallmark) found the
same generic look: mono caps labels, numbered kickers, one accented word in
the headline, orbit rings, hover fills in four colours, count-up figures and a
callout with a side stripe. Three directions were mocked up and reviewed
again; all three reviews picked the "reference book" one: ruled paper,
tables instead of cards, figures in mono only where they are figures. It is
built on Onest, Literata and IBM Plex Mono, self-hosted under new names so the
year-long font cache cannot serve the old faces.

The public pages open light, because the direction is a light paper; a reader
who picks dark keeps it. The console keeps its dark default.

The domain root was a sign-in form for anyone without a session, so a person
following the bare address met a password field before the résumé. A guest on
`/` now gets `/about`; signing in is one link away in the menu.
That link pointed at `/`, so it looped back to `/about` until v0.99.0: for a
guest the menu's «Платформа» now goes to `/login`, which sends a signed-in
reader on to `/`.

The "How it was built" section names CLAUDE.md and the release and unslop-ui
skills in plain text and says they are local: the tests hold the page to
naming only files and commands a reader can find in the repository.


## 2026-11-13

### Decision
Answer a refused command with its own text in the bot's error handler

### Why

The menu's read buttons called `execute` without catching `CommandError`, so
maintenance reached the global handler: the person saw "something went wrong"
and the journal got a traceback for what was a deliberate refusal. The fix is
in the handler rather than in each button, so a button added later cannot
bring the gap back. A `CommandError` carries text written for the user, which
is why showing it is safe and logging it is noise.

The maintenance page no longer promises "a few minutes": a deploy alone takes
that long, and planned work takes longer.

## 2026-11-13

### Decision
User collections as data in two shared tables, not tables per user

### Why

A collection is a description (title and fields as JSON) and its records
(values as JSONB). Creating one is an insert, never `CREATE TABLE`: a schema
changed from the browser would put DDL behind a web form, outside review and
outside the pre-migration backup, and thousands of small tables would cost
the catalog, the planner and every backup. Every record query is cut by an
indexed `collection_id`, so the size of the shared table does not reach a
reader: a collection holds at most 2,000 rows.

The same description is the planned format for templates (JSON in the
repository) and for sharing a collection with another account later:
deploying it is creating a collection from the description and, if asked,
copying the records into it.

Nobody writes code into a collection. The only text processing planned is
substituting `$Field$` into a message template, sent to the collection's
owner only. Existing features (notifications, automation, the bot) are to be
offered as options of a collection rather than reinvented.

## 2026-11-13

### Decision
A new plugin with a page is also opened in the demo, when the demo can work

### Why

The demo menu showed five of the eight plugins only because `demo = True`
was never set on the rest, not because they could not work there: a visitor
saw less than the platform has. A new plugin with a page therefore ships with
`demo = True`, as long as its page does its job for a guest: no Telegram link,
no push subscription, nothing set up outside the page. Reminders fail that
test (a guest has nowhere to receive one), so they stay out. A plugin opened
in the demo declares its tables in `tables` with a `user_id` column, so the
daily cleanup removes guest rows, and gets sample data when an empty page
would show nothing.

## 2026-11-14

### Decision
Record what a reader does on `/about` and `/project` in the visit log, not in
a new table or a third-party recorder

### Why
The owner wants to know what a recruiter did after reading, not only which
pages were opened. Yandex Metrica's Webvisor or Microsoft Clarity would replay
every movement, but they need cookies, a consent banner, a foreign script in
the CSP and hand the data to a third party, which undoes the cookieless log of
v0.74.0. The contact clicks of v0.94.0 already went into `visits` with the
visitor hash, so actions follow the same path: a new kind, the name in the
path, no migration, and they land in the reader's session for free.

### How it is done
- Names are a fixed list on the server, so a script cannot fill the log with
  arbitrary text. The per-address limit of `/contact` went from 30 to 120 an
  hour, and a refusal there no longer counts towards the day-long block of
  v0.93.0, like `/api/events`: a reader who reloads `/project` and runs every
  scenario a few times would otherwise have been shut out of the whole site
  for a day by a beacon they never see.
- Each name is sent once per page view: whether a reader did it is what
  matters, and repeated clicks would bury the route.
- Copying is recorded as a fact, not as the copied text, and every selection
  is not recorded at all: selecting while reading is a habit and says nothing.

## 2026-11-17

### Decision
A Files plugin for passing files between one's own devices and by a public
link, with its own web routes instead of a page-description element

### Why
The owner needed to move a screenshot from a fresh mini PC with nothing but
the site. Telegram was left out on purpose: whoever has Telegram sends the
file there. A page description is JSON of forms and tables and cannot carry a
binary body, so the plugin brings its own routes the way it already may bring
Telegram handlers through `router()`. A generic upload element, download route
and link mechanism in the platform would be twice the code for one user; the
owner chose the routes.

### How it is done
- 24 h for every file, no pinning, delete by hand any time. 50 MB a file and
  500 MB for the whole server: the disk is small and the job is "a few photos
  or a short video to another computer". Files are not in the backups.
- Every account can upload; only an admin with a passkey creates public links.
  With open sign-up anybody could otherwise host malware or phishing on the
  domain for a day, and a blocklisted domain would take `/about` with it.
- No one-time links: messengers and mail scanners open a link to preview it
  and would burn it before the person does. The link lives as long as its
  files and can be switched off.
- Not on the demo at first: the owner wanted to try it first. Added in
  v0.103.0 (see the entry below).
- The token is in the URL, so it reaches the `aiohttp.access` lines of the
  journal. Accepted: the journal is readable only on the server, and a link
  lives a day at most.
- "Admin with a passkey" means the account has one registered, not that this
  session signed in with it. A password-only admin session can still make a
  link, but it can already download the same files, so it gains nothing; the
  plugin sees an identity, not the session, and threading the session flag
  through the page contract is not worth it for this.
- Startup removes only orphan names the plugin itself mints (32 hex, maybe
  `.part`), so a `FILES_DIR` pointed at a shared folder cannot wipe it.

## 2026-11-21

### Decision
Files on the demonstration, with guest limits of their own

### Why
The owner tried Files on production and wanted visitors to see it. A guest
can only download what the same cookie uploaded and can never make a public
link (that needs an admin with a passkey), so the demo cannot hand a file to
anyone else; the one remaining risk is a full disk.

### How it is done
- 5 MB a file, 5 files a guest, 50 MB for all guests together, inside the
  server's 500 MB. The daily demo cleanup deletes the rows; the sweep then
  removes files with no row.
- The demo mounts every demo plugin's `web_routes` under `/demo`, with an
  identity read from the guest cookie only (no cookie, no identity; nothing
  is minted on an upload), behind the demo's per-address limit, and skips
  routes under the plugin's `public_prefix`.
- `share_files` gained `user_id` (migration 027): the demo cleanup and the
  admin demo block delete and count by `user_id` in every plugin table, and
  this was the only table without it.

## 2026-11-22

### Decision
Take the whole site out of search engines

### Why
Google had indexed `/about`, `/demo` and its pages on both domains. The owner
wants the visit log to show the recruiters the owner sends links to, not people
arriving from a search, so the earlier choice to make `/about`, `/project` and
`/demo` indexable is reversed.

### How it is done
- Every response carries `X-Robots-Tag: noindex, nofollow`, set with the other
  security headers, so no page, image or new route can be missed.
- robots.txt and the sitemap are left as they were. A page has to be crawled
  for its noindex to be read; disallowing it would keep the old entry in the
  index without a snippet. Once the pages are gone, `Disallow: /` can follow.
- The fastest removal is Search Console's Removals tool, on the owner's
  account; the header keeps them out after its six months run out.
- Open Graph previews in messengers still work: a noindex header does not stop
  a preview bot from reading the page.


## 2026-12-21

### Decision
Run web password work in one dedicated thread and bound admission to four
jobs including the running one. Return 503 with a two-second retry hint
when full. Keep database operations on the original thread.

### Reason
An unrelated static request waited hundreds of milliseconds during login.
The shared event loop also serves the bot. Each scrypt calculation consumes
substantial memory, so unrestricted parallel hashes would trade one stall
for memory pressure. Recheck credentials and registration policy after the
wait, and clear only login attempts up to admission. Keep the synchronous
database pool while measuring handler time, SQL calls and loop lag.

## 2026-12-21

### Decision
Inline the local font declarations, version page scripts by content and
load the Telegram widget only after the user requests it.

### Reason
The font stylesheet import delayed first paint by one network round trip.
Omitting any of the six WOFF2 files loaded on the Russian résumé changed
the rendered page. Keep the files and their Unicode ranges. Script URLs
can now stay in the browser cache across releases until the bytes change.
Keep the service worker on its stable update URL. Render the local Telegram
button first so opening the console does not depend on a third party.

## 2026-12-21

### Decision
Use browser prefetch on intent between the two public documents and
embed the console command metadata on the first render.

### Reason
A navigation spent about 275 ms waiting for the first byte. Native
prefetch keeps full navigations, history and view transitions. Limit it
to guest links since the menu can contain account controls. Mark
speculative responses so an abandoned hover never becomes a view.
The command chips waited an additional network round trip for a small
list already available to the renderer. Share its builder with the API.

## 2026-12-22

### Session reads on the shared event loop

Start with protected GETs and localized documents. Use one autocommit
statement for the live session, user and throttled last_seen update. Separate
async capacity keeps synchronous borrowers from blocking the loop while
waiting for a connection held by a suspended coroutine. Keep the existing
total cap. SSE rechecks revocation throughout the stream. Mutations retain
their existing transaction boundaries.

Local aiohttp TestClient, signed in, 160 requests per scenario, median of
three p95 values in milliseconds against 5392f56. Eight concurrent requests
reduced client latency from 11.11 to 9.69 for /, 4.35 to 2.09 for
/api/commands and 11.62 to 9.73 for /about. Loop lag at a 1 ms probe fell
from 10.51 to 5.80, 3.62 to 1.02 and 10.47 to 6.44 respectively.
Async checkout p95 reached 4.34 ms on /. SQL wall time can rise as other
handlers run during a query. These results do not explain production spikes.

Skipping the entire view recording path in a temporary test brought /about
to 5.53 ms at concurrency eight and 1.07 ms at concurrency one. This estimates
the maximum savings from moving view writes out of the request.

### Background page views

Queue only views, including activation of a prefetched page. Capture the
event time before enqueueing so a later contact saved immediately still
sorts after the view. Keep raw requests and IP addresses out of the queue.
One worker uses the existing synchronous repository in a thread, keeping
the same connection budget. Notify live admin pages after commit.

The queue holds 256 waiting views. Drop the newest view on overflow and
warn. A failed insert is logged and skipped. Shutdown waits up to five
seconds for the queue to drain. An insert already running in a thread
may finish later. A crash can lose pending views. Sign-ins, sign-ups,
contacts and actions still write inline.

Three paired local runs against the async session implementation, each
with 160 signed-in /about requests per scenario, gave median p95 latency
of 1.68 to 1.29 ms at concurrency one and 10.76 to 7.04 ms at eight.
At eight, p95 loop lag fell from 6.38 to 3.75 ms. Background inserts are
outside the request SQL metrics.

# AI_CONTEXT

## Project goal

Automation Platform is a modular automation system with two entry points:
Telegram and a web interface. Each feature is implemented as an independent
plugin that works identically on both.

## Architecture principles

- Plugin-based architecture
- Repository pattern
- PostgreSQL persistence
- Separation of concerns
- Transport-independent business logic
- Database schema managed through sql/migrations/

## Entry points

The platform exposes the same command set over two transports.

- Telegram through aiogram polling
- Web through aiohttp

Neither transport knows about the other. Both build an `Identity` for the
caller and hand it to `PluginManager.execute()`.

## Identity

Users are identified by `Identity`, stored as `kind:id` in the database
(for example `telegram:-1001234567890`, `web:alexey`).

Namespacing by transport means the same numeric id arriving on two transports
never resolves to the same user.

Web identity resolution lives in `app/web/auth.py`: it reads the session
cookie, loads the account behind it and returns `Identity(WEB, username)`.
Everything downstream — plugins, repositories, notifications — receives that
identity and never sees a password, a cookie or a token.

A web account can be paired with a Telegram chat through `telegram_links`,
one to one in both directions. The pair records that two identities belong to
the same person; it never moves data. Web rows stay under `web:<name>` and
Telegram rows stay under `telegram:<id>`.

`PersonResolver` turns that into the set of identities a read may span.
Reads, deletes and clears are widened across the pair, in both directions, so a
note written in the bot is visible in the console and removable from it. Writes
are **not** widened: a row is stored under the identity that wrote it, so the
history records where each note came from and unlinking is a single delete
rather than a row-by-row move back. Snippets read the same way: a linked pair
shares one list.

A note is addressed by its position in the numbered list, never by its row id:
the id is a global sequence, so it would leak how many notes other people have
and give a number to try. `NotesRepository.entries()` returns `(id, text)` so
the plugin can map a position to a row, and `delete()` is scoped to the
identities being read as well as to the id.

The console loads the Telegram Login Widget on demand. When linking is
enabled, the unlinked account gets a local button with the bot name and
nonce-bearing callback URL. A delegated click handler copies those values
to a new script as `data-telegram-login` and `data-auth-url` before inserting
it. A script load error allows a retry.
Verification lives in `app/web/telegram_auth.py` and
is two checks more than the signature: the payload must be recent
(`TELEGRAM_LOGIN_MAX_AGE_SECONDS`) and must carry a nonce issued to the browser
that started the flow. The signature proves a real Telegram user signed it; the
nonce proves this browser is the one presenting it.

## Access control

Two independent layers, both required, doing different jobs.

1. `X-Platform-Auth`, a shared secret in `WEB_ACCESS_TOKEN` verified by
   `verify_access()` as middleware on every route. It is injected by the
   reverse proxy and proves the request came through it, not around it. It is
   a transport property: it says where the request came from, not who sent it.
2. A session cookie issued by `POST /login` and checked by
   `resolve_identity()`. It says who the user is, and it is what separates one
   user's notes from another's.

3. Passkeys (`app/web/passkeys.py`, WebAuthn through the `webauthn` package).
   An account with a passkey gets no session from the password alone: `POST
   /login` answers with a second step whose challenge lives in memory for
   five minutes under a `platform_passkey` cookie, and `POST /login/passkey`
   opens the session with `sessions.passkey = TRUE`. `resolve_user` drops
   `is_admin` for a session without that flag, so every admin check — the
   admin middleware, the menu, maintenance, languages, events — needs a
   passkey without being told. A password session may add only the first key
   (and is then marked); later keys and removal need a confirmed session.
   The relying party is the host of `PUBLIC_BASE_URL`; without it passkeys
   are off and nobody is an admin. `app.manage reset-passkeys` removes an
   account's keys and sessions. `/login/passkey` and `/passkey.js` stay open
   in maintenance, so an admin with a key can still get in to switch it off;
   a first key cannot be added while maintenance is on.

The sign-in and sign-up pages are public, plus `/health`, which must be able to
answer while the database is down, and the two static documents `/about` and
`/project` (they read nothing from the database and render no user data, which
is the only reason they may work without a session).

Accounts exist only in the application. Caddy holds no credentials — see
docs/DECISIONS.md for why `basicauth` was removed. Sign-up is governed by the
single `SIGNUP_OPEN` flag, and when it is false the sign-up page does not
exist at all.

`WEB_HOST` defaults to loopback for this reason. See docs/DEPLOYMENT.md.

## Command flow

1. Input arrives on a transport
2. `parse_command()` splits it into command and arguments
3. `PluginManager.execute()` finds the owning plugin and calls `execute()`
4. The plugin returns a `CommandResult` carrying transport-agnostic text
5. The transport renders the result

The Telegram "/" menu lists the enabled plugins' chat commands.
`PluginManager.menu_changed()` publishes it through `publish_menu` (set to
`bot.set_my_commands` in `app/main.py`) at startup and whenever
/admin/settings changes the disabled set; a failed publish is only logged.

Plugins declare their commands in `commands`. The platform routes them
automatically, so plugins contain no adapter code. A plugin overrides
`router()` only when it needs transport-specific handlers, such as inline
keyboards.

## Database layer

PostgreSQL. All access goes through the shared `Database` helper and
repositories using context managers. The migration from SQLite is complete
(DECISIONS 2026-07-16) and the app has been psycopg-only since — moving to
PostgreSQL is done work, never propose it again.

`Database` manages psycopg pools. `connect()` borrows a synchronous
connection and returns it on the way out of the `with` block, committing or
rolling back as the block dictates. Both pools share `DB_POOL_MAX_SIZE`
(20). The web app opens and closes an async pool for session reads. Its cap
is the smallest of eight, half the budget rounded down and the capacity
above the synchronous minimum. The rest stays synchronous. With no room
for an async connection, session reads use the synchronous path.
`DB_POOL_TIMEOUT_SECONDS` (5) makes a request fail fast when
the pool is full. Still count queries and never let a loop call a repository —
the pool removes the per-connection cost, not the per-row one.

Repositories:
- notes_repo.py
- reminders_repo.py
- snippets_repo.py
- bookmarks_repo.py
- api_keys_repo.py
- links_repo.py
- users_repo.py
- sessions_repo.py
- expenses_repo.py
- subscriptions_repo.py
- applications_repo.py
- visits_repo.py

Schema is versioned in sql/migrations/.

## Plugin contract

Each plugin exposes:

- name
- version
- description
- commands
- execute(command, args, identity)
- router() (optional)
- on_startup() / on_shutdown()

A plugin may also declare:

- `page` — a web path it owns, or None. `PluginManager` builds the route table
  from what plugins declared; a path no plugin claimed has no route.
- `web_only` — refuse the command in a chat. The check is in the router, so a
  plugin does not inspect `identity.kind`.
- `demo` — whether the page belongs on the public demonstration. **Default
  off.** See "The demonstration" below.
- Languages: `app/web/i18n.py` and `app/web/locales/*.json`. Templates of
  /about and /project use `{{key}}`; `__PREFIX__` in a value becomes `/en` on
  English pages. Script strings sit under `js` and reach the page as
  `<script type="application/json" id="i18n">`. A language outside
  `i18n.RELEASED` is admin-only and absent from sitemap, robots and hreflang.
- Phone layout: the plugin page template has one `@media (max-width: 40rem)`
  block. Tables there become stacked cards whose labels come from each cell's
  `data-label`, set from the column label in `drawTable`.
- Table flags: a column may set `link` (an «Открыть» anchor), `copy` (a
  clipboard icon beside that link, copied in the browser with no request) and
  `nowrap`; a table may set `compact`. `nowrap` cells and a compact table's
  buttons stay on one line only from 900px, because at tablet width they
  pushed the table wider than the page.
- `page_script` — a path to a script appended to the plugin page's own script,
  inside the same closure, so it can use `root`, `send`, `refreshLive` and
  `showMessage`. Files uses it for the upload area.
- `web_routes(identify)` — aiohttp routes the plugin serves itself, for what a
  page description cannot carry: a binary body in or out. `identify(request)`
  is the session's identity or None. The server mounts them behind a check
  that the plugin is enabled (404 when it is switched off). Routes stay behind
  the session unless they start with the plugin's `public_prefix`, which the
  server adds to the public paths.
  A route answers a miss with `app.web.responses.not_found()`. A plugin that
  needs the site's public address reads `Config.PUBLIC_BASE_URL`, never
  `app.web`.
- Table extras: a column with `pick` draws a checkbox per row holding the
  cell's value; a table tool with `picked: "<param>"` sends the checked values
  joined by commas under that name. A ticked box holds the live refresh, as
  typing does. A `link` column also accepts a site path (`/…`, opened in the
  same tab) and takes its anchor text from `text`.
- `check` — for a plugin without a page, the read-only command with no
  arguments that `manage.py verify` runs after a deploy. A plugin with a page
  is checked through `page_view`.
- `tables` — `{table: label}` for every table the plugin owns.
  `app/plugins/tables.py` collects them from every plugin class in
  `app/plugins`: `data_tables()` feeds the row counts on `/admin/status`,
  `demo_tables()` (tables of `demo` plugins) the guest cleanup and the demo
  block. `TestPluginTables` fails when a table in the schema has no owner, so a
  new plugin cannot leave its guests' rows behind.
- `command_args` — the fields a command with arguments needs, keyed the same
  as `commands`. Each field is a `(type, label)` pair, `type` being `text` or
  `number`; the label is the prompt drawn under the input. A command absent
  from it takes no argument and runs on a click; a command present reveals a
  labelled form whose values are joined by spaces into `args`.
- `accepts_links` / `receive_links(identity, urls, text)` — take a chat
  message that is not a command and has link entities. `PluginManager` pulls
  the URLs from the entities and hands them to the first enabled plugin that
  accepts links, the same way `accepts_files` routes documents. The menu's
  input flow runs first, so a link typed as a note stays a note.
- `live: true` in a view — the page re-asks for `view` every 10 s while the
  tab is visible and on return to it, and redraws only if it changed. It
  waits while the reader types, edits, has a dialog or panel open, or the view
  carries `hold: true` (the one-time key notice). Bookmarks and Snippets set it.
- `page_view(identity)` — return a description of the page.
- `page_action(identity, action, payload)` — handle what the page did, return
  the same description with the change applied. Every payload value arrives as
  a string; the plugin converts and validates.

## Pages

A plugin with a page answers with a description, not with markup: a title,
forms, a chart, a table, numbers. The web layer paints what it is told and
knows nothing about the plugin's subject, so a plugin adds a field without the
platform growing a branch for it. The description is embedded as JSON and the
browser paints it, so the first load and every redraw after an action go
through one renderer. Everything reaching the page goes through `textContent`,
so user text is never markup.

Plugins talk to the automation engine through `manager.events`, an
`EventBus` in `app/core/events.py`. A plugin declares `automation_events`
(name → label, data keys) and `automation_actions` (name → label, fields),
publishes with `self.publish(...)` after a change, and runs an action in
`automation(identity, action, params, chain)`. The core knows no plugin's
events; the automation plugin reads the declarations through the manager.

A `CommandResult` can carry `preformatted=True` (sent in Telegram as a `pre`
entity, never through a parse mode) or `file=(name, bytes)` (sent as a
document). A document sent to the bot goes to the one enabled plugin with
`accepts_files`, after the size in `max_file_bytes` is checked.

A row action with `copy: true` is not a redraw: the page asks the plugin for
the text (`view.clip`) and writes it to the device's clipboard. A `panel` is an
editable title and text with an optional `save` action; `notice` is a line
shown after a redraw.

Root-run host scripts (`scripts/ssh-digest.sh`, `scripts/update-check.sh`)
are copied to `/usr/local/sbin` by hand, never run from the checkout, and send
through `app.manage notify-admins` as `automation`.

The /project diagram draws one box per shipped plugin, 68 wide on a 72 step
from x=24; `project_page.js` keeps the same step for the moving dot, and
`tests/test_seo.py` fails when a plugin is missing from the drawing.

Optional parts of a description: `layout` (the order of sections), `tools`
(page-level buttons), `keep` (values the page sends back with every action,
such as which screen is open), `list` as an array of tables, a table's `tools`
(buttons under its title), a `hidden` field, and a form's `cancel` button and
`focus` flag (scrolled to and focused on draw). A form sends the month on
screen when the page has one.

Why this and not a vocabulary in the core: the core already carries a rule
that business logic stays transport-independent. Adding a form-and-chart
vocabulary to the core would make every plugin depend on the platform for
something only the web has to understand. `CommandResult.data` is the
lightweight form of the same idea for a command that wants to be structured;
`page` is the full form.

An analytics screen is a page and not a command. Recording a cost through
commands means `/spend 320 еда`, another month means a different command, and
a chart cannot be built from a sentence. That is the terminal problem the
project exists to leave behind, reached from the other direction.

A form's row is a `<div>`, not a `<form>`, so there is no implicit Enter-to-
submit; the renderer restores it by listening for Enter on the row and firing
the submit button, skipping `select` fields where Enter means "pick an option".
A `<input type="date">` opens the browser's calendar on any click — a plain
click by itself only works on the field's icon in some Windows setups, so the
renderer calls `showPicker()` to make the whole field behave the same.


**Live numbers on `/project`.** Plugins, commands and migrations come from
the code. Test functions (a `def test_` count, not pytest's parametrized
cases), the latest `v*` tag and the number of tags are read once per process
from the checkout; time since the last deploy is the process's age.

**Expiry and disk watch** (`app/watch.py`). Started by `app.main`, it checks
once at start (no message) and then daily at 09:00 in `DISPLAY_TIMEZONE`: the
certificate of the `PUBLIC_BASE_URL` host (warn under 14 days), the domain by
RDAP through rdap.org (under 30 days; a failed lookup is only logged) and the
root disk (80% or more). Warnings go to the active admins through the
notifier; the last dates are on `/admin/status`.
## Current plugins

- Notes: /add, /notes, /del, /clear
- Collections (`app/plugins/collections.py`, page `/collections`, no
  commands): `collections` holds a title and the field list as JSONB
  (`[{key, label, type, required, options, dropped}]`, keys `f1`, `f2`…; a
  dropped field stays in the list marked `dropped`, so its key is never
  handed out again and its old values never meet a new type),
  `collection_records` the values as JSONB keyed by field key. Records are
  reached only through a collection the reader owns (`user_id` in
  `_readable_as`), so every record query carries `collection_id`. Values are
  checked by `value_of` against the field type on every write; nothing a user
  types becomes SQL, markup or code. One page, three screens chosen by
  `keep` (`collection`, `screen`): the list, the records and the fields.
  Limits: collections per person from the `collections.per_user` setting
  (counted under an advisory lock on the person's smallest identity), 20
  fields (100 with dropped ones), 2,000 records, field text 500 and long text
  5,000 characters. The record list trims every string to 81 characters in
  SQL, so a page of long texts is not read whole on each refresh.
- Live updates (`app/web/live.py`): `GET /api/events` is a Server-Sent Events
  stream per signed-in tab. `LiveHub` keeps one queue per tab, keyed by
  identity, and `changed(identity, page, origin)` fans out to every identity of
  the person (`PersonResolver`). Events carry only the page path and the
  originating tab id (`X-Tab` header, `[A-Za-z0-9-]{1,64}`); the page refetches
  its own view. Plugins report through `BasePlugin.changed(identity)`; the
  manager calls it after commands, files and links, the server after a page
  action other than `view`, and plugins call it from workers and callbacks
- Stream rules: 20 tabs per identity, 500 in all (429 beyond); a ping event
  every 25 s, and the session is rechecked on each ping and each event, so a
  revoked session ends the stream; `WebServer.stop` closes every stream first
  so a restart is not held up; `Cache-Control: no-transform` keeps Caddy's
  `encode` from buffering it
- Admin channel: a stream opened by an administrator also gets
  `LiveHub.admin_changed(*pages)` events. Emitted from `WebServer`: a recorded
  visit → `/admin/visits` and `/admin/sessions`; a sign-in, sign-up, sign-out
  or an ended or switched account → `/admin/users`; feedback →
  `/admin/feedback`; a stored ERROR record → `/admin/errors`
  (`ErrorLogHandler.on_saved`, hopped onto the loop in `main.py`, since a log
  record can come from any thread). Writes from `app.manage` run in another
  process and reach no page.
- Both kinds of page connect through `app/web/events.js` (`liveEvents`):
  `/api/events` with retry backing off from 2 s to 60 s, closed while the tab
  is hidden, a resync on reconnect, on return and before each retry, and
  `connected()` false after 60 s without a ping. The plugin page has it
  inlined after `plugin_page/*.js`; the console and admin pages load
  `/events.js` before `/live-page.js`.
- The console `/` and the admin pages use `app/web/live_page.js`: on an event
  for its own path it refetches the page and swaps each `[data-live]` block
  that changed, re-creating `<script src>` inside it so `push.js` runs again.
  The Telegram button still waits for a click after a swap. A block someone
  has typed in is left alone until
  the page is reloaded; focus alone does not hold a refresh back (`/admin/visits`
  autofocuses its filter) and is put back on the same field after the swap.
  Without a ping for 60 s the page polls itself every 10 s: some networks (a
  corporate proxy on the work laptop) buffer the event stream. The account panels emit `/` for the person on a
  Telegram link or unlink, a new or removed device (also one push drops after a
  404/410, through `WebPushChannel.on_forgotten`), quiet hours and sign-out;
  `PushRepository.add` reports whether the device is new, because `push.js`
  re-registers on every load and would otherwise refresh the page in a loop.
- Page side: a refresh carries the action counter it started at and is dropped
  if an action happened meanwhile; a refresh that cannot run (an action in
  flight, a field being edited) is remembered and run when it can. Without a
  ping for 60 s the page falls back to polling every 10 s on `view.live` pages.
  A hidden tab closes its stream and refreshes when it is shown again
- Reminders: /remind, /reminders, /cancel, page at /reminders (add with repeat,
  delete, snooze); bot snooze buttons are callbacks `rs:<id>:<10|60|tm>`
  handled by the plugin's own router; delivers through notification channels
- Snippets: page at /snippets, /snippets, /snippet_get N, text files sent to
  the bot
- Bookmarks (demo: no fetch, no keys, no live refresh for guests): page at
  /bookmarks («Ссылки»), /links, links sent to the bot,
  `POST /api/links` with a personal key (iPhone Shortcut), `/links/save`
  (bookmarklet popup, session + CSRF form); keys are created and revoked on
  the page;
  titles fetched in the background through a resolver that drops non-public
  addresses; one row per normalized URL
- Subscriptions: web-only `/subscriptions`, migration 028. Calendar recurrence
  preserves the original billing day across short months. Confirmation checks
  ownership and revision and writes the optional expense in the same transaction.
  The worker claims tomorrow's active non-guest occurrences once per date
  before delivery through Notifier, including its quiet hours policy.
- Expenses: page at /expenses, web-only; spending by category plus incomes
  (`salary` or `other`), edited in place, categories renamed or archived
- Applications: page at /applications, web-only, statuses are a state machine
- Tasks: page at /todo, web-only, a kanban board with deadline notifications,
  descriptions, repeats and an archive of tasks done over a week ago
  (a changed deadline clears `notified_at`, so it is reminded again). The
  hourly worker reminds from 09:00 in `DISPLAY_TIMEZONE` about tasks due that
  day (`TasksRepository.due_on`); the plugin's "today" is that zone's
- Files (`app/plugins/files/`, on the demo since v0.103.0): page at /files, web-only,
  for every account. Upload by button, drag and drop or paste
  (`POST /files/upload`, raw body, name in `X-File-Name`, streamed to
  `FILES_DIR` or `<repo>/data/files` under a random name), download at
  `/files/get/<id>`. 50 MB a file, 500 MB for the whole server (an in-memory
  reservation covers uploads in flight). Every file is deleted 24 h after
  upload by a sweep every 10 min; files on disk with no row are removed at
  start and by the sweep. On the demo a guest gets `/demo/files/upload` and
  `/demo/files/get/<id>` (the demo mounts a plugin's `web_routes` under
  `/demo` with a cookie-only identity, behind the demo rate limit, never its
  `public_prefix`), 5 MB a file, 5 files, 50 MB for all guests. Public links (`/s/<token>`, admin with a passkey only) cover the
  ticked files, live until the last of them expires, store only the token's
  SHA-256 and are shown once. The link page has no script and a CSP of its
  own; a file is always `attachment` + `octet-stream`, except
  `?view=1` for PNG, JPEG, GIF, WebP, MP4, WebM and MOV, recognised by their
  first bytes, which come inline with a `sandbox` CSP. 20 unknown links an
  hour from one address answer 429, which counts towards the day-long block.
  The link page has no `</head>` on purpose, so the theme script is not
  injected into a page whose CSP allows no script.
- Automation: page at /automation, web-only, rules between plugins
- System: /plugins, /help, /status

## Statuses as a state machine

`STAGES` in the applications plugin is the single declaration: each stage
carries its label and the stages it may move to. The buttons on a row are
drawn from it and `_set_stage` checks against it, so the page cannot offer a
move the server would refuse, and a stale page cannot talk the server into
skipping a stage. `offer` and `rejected` are terminal.

The funnel is one `counts_by_status` group-by, and the arithmetic that matters
is that a rung counts the stage **and every stage after it**. A status is the
stage an application is in now, so an application at `interview` has already
been answered; counting occupied stages reported 2 answered out of 2 still
waiting — a hundred percent out of four where half had progressed. The
denominator is everything ever sent, rejections included, because a rejection
is an outcome of having applied; excluding it flatters every later stage.

A repository that enforced transitions would be deciding something about the
feature rather than about storage. It stores and reads; the schema's CHECK is
what keeps a stored stage real on any path that writes one.

## Notification layer

`Notifier` routes a message to the channel matching the target's transport.

- TelegramChannel sends through the bot
- WebPushChannel (kind `web`) sends a web push to every device the account
  enabled (`push_subscriptions`, pywebpush, VAPID keys from `.env`); a 404/410
  from the push service forgets the device. Sent with `Urgency: high`;
  without it an iPhone gets the push minutes late. WebChannel, the old log-and-drop
  placeholder, remains for tests only
- `LinkedChatResolver(users, links, push)` sends to devices first: a web
  account, or a Telegram chat linked to one, with at least one device resolves
  to the web identity; otherwise to the linked chat as before
- `Notifier.reachable` answers whether a message would go anywhere; reminders
  use it to refuse a reminder with no devices and no chat
- Subscriptions are taken only for push-service hosts (`push_repo.PUSH_HOSTS`):
  the endpoint comes from the browser and the server POSTs to it

- `Notifier.deliver(target, text, url="/", buttons=(), urgent=False)`: `url`
  is where a push click leads, `buttons` are `(label, callback_data)` for
  Telegram only. Channels take the same `url` and `buttons`
- Quiet hours: `QuietHours(users, links, held)` is passed to `Notifier`; a
  non-urgent message to an account inside its window (`users.quiet_from/to`,
  `DISPLAY_TIMEZONE`) is stored in `held_notifications` and reported as
  delivered. `Notifier.run()`, started in `main.py`, releases held messages
  every minute once the window is over

Adding a transport means adding a channel, nothing else.

`Notifier.deliver` returns whether the message actually went anywhere, so a
caller can tell "delivered" from "handled but undeliverable" — `TelegramChannel`
returns true after a real send, `WebChannel` returns false. An optional
resolver answers "where should this reach, given who asked", and may return an
identity naming a different transport than the one the request arrived on:
`LinkedChatResolver` sends a web account's notification to its paired chat, and
falls back to the web identity when there is no link. That is the only place
that decides delivery crosses transports.

A reminder that has nowhere to go is refused at create time rather than left
to fail later: the reminders plugin asks `Notifier.destination` before writing
the row, and a web account with no Telegram link gets a message telling it to
link first. A reminder that is already due with nowhere to go is given up on
after three passes rather than retried for ever, and a delivery that raises is
retried indefinitely — that is an outage.

Reminder times are rendered in `DISPLAY_TIMEZONE` (`_format_remind_at`, via
`ZoneInfo`), the same setting `/admin/visits` uses, not in the host's own zone —
the box keeps UTC and the reader sees their own wall clock. The setting defaults
to UTC, so a deployment that never sets it stays on UTC; this one names Moscow
to read as MSK.

## Web interface

The aiohttp cleanup context owns one password worker per application.
Only password hashing and verification leave the event loop. Before issuing
a session or starting a passkey challenge, login rereads the account and
stored hash. Registration rechecks the open flag before inserting.
A cancelled waiter retains its queue slot until the underlying job finishes.
Protected GETs and localized documents preload the session and user in one
async statement, including a conditional last_seen update. Other methods
keep synchronous checks. GETs cache the effective user except for /api/events, which
must check for revocation throughout the stream.

For non-streaming web requests, the server logs handler duration, SQL call
count and cumulative execute/executemany time at INFO from 50 ms and DEBUG
below that. The pool cursor uses request-local counters. SQL time excludes
pool checkout and explicit commit. Async SQL includes time waiting for the
event loop to resume after I/O. Every minute the server logs the maximum lateness
of a 20 ms event loop timer.

`app/web/server.py` holds `WebServer`: its state, the middlewares and the one
route table. The handlers live in mixin classes it inherits, one module per
area: `account.py` (console home, Telegram link, push, quiet hours),
`signin.py` (login, signup, logout), `console.py` (plugin pages, commands,
`/api/events`), `documents.py` (public pages, SEO, `/project/trace`,
feedback), `links.py` (links API and save form). Helpers more than one of them
needs are in `common.py`. Mixins rather than `install(app)` like the admin area
and the demo: the handlers share the server's repositories, limiter and CSRF
signer instead of owning their own.

The plugin page script lives in `app/web/plugin_page/` as `draw.js`,
`actions.js` and `live.js`. `render_plugin_page` joins them, in that order,
into the one inline script of `_plugin_page.html`, inside the same function
scope, so they share names and the page costs no extra request.

An address nothing serves gets `templates/not_found.html` with a 404, and so does
a non-admin asking for the administration, so the two answers are identical. A
missing demonstration page gets the same page.

`/project/trace` runs one of the fixed `TRACE_SCENARIOS` and returns the stages
it passed, for `app/web/project_page.js` to draw. It is public and limited per
address, takes no command text, and nothing it runs writes. The notification
stage of the reminder scenario is drawn, not executed.

`/project` keeps both reading depths in the markup as `.lens-brief` and
`.lens-deep`. A claim about the platform changes in both places. Without the
script only the engineering text shows.

The light theme lives in `templates/_theme.html`: the palette and an inline
script. The `_nonce` middleware adds it to every HTML page with a head. A new
colour goes in as a variable with a light value, and a colour used as text must
pass the contrast test in `tests/test_seo.py`.

A page with `<meta name="theme-default" content="light">` opens light unless
the reader chose a theme; the public pages carry it, the console does not.
The public pages' own tokens are in `_page_styles.html`: `--paper`, `--ink`,
`--mute`, `--rule`, `--acc`, `--low` and the rest, dark on `:root` and light
under `html:root[data-theme="light"]`, which outranks `_theme.html`. The older
names (`--bg`, `--text`, `--accent`…) are mapped onto them for the menu and the
dialogs.

The plugin pages (`_plugin_page.html`, both the console and `/demo/<page>`)
take `app_styles()` from `_app_styles.html`, the stylesheet the public pages
used before the redesign. Restyling `_page_styles.html` does not reach them.

The résumé is `/about` under `@media print` in `_page_styles.html`. Its contacts
replace the contact section through `.print-only`, and `_person` in `app/web/documents.py`
holds them for JSON-LD, so a changed contact changes in all three.

The public pages have no decorative motion: no scroll reveals, count-ups or
looping shapes. What moves is the target mark of the `/about` summary and the
trace on `/project`, both in answer to the reader.

Kanban cards carry `view-transition-name: task-<id>`, so ids on a page must stay
unique. `redraw` animates moves, deletes and sorting only, never card edits.

- GET /login, POST /login — sign-in form
- GET /signup, POST /signup — registration, 404 while SIGNUP_OPEN is false
- GET /about, GET /project — static public documents
- POST /logout — ends the session
- GET / — HTML console
- GET /api/commands — plugin and command metadata. The console embeds the same
  list as escaped JSON in the initial HTML using `_command_list()`
- POST /api/command — execute a command
- The console's command list is rendered as clickable chips. A click puts the
  command into the input box with a trailing space, so a command with arguments
  is one click plus the text and a command without arguments runs as-is. The
  chips reuse the `/api/commands` metadata — no plugin declares a signature for
  this, and no server change was needed.
- POST /api/page/action — a plugin page reporting what was done; the target
  page is named in the body because the endpoint is shared, and the answer is
  the page description again
- one GET route per declared page (e.g. /expenses), built at app start
- GET /demo, /demo/{page}, POST /demo/api/action — the public demonstration,
  reachable without a session
- GET /health — database health check
- GET /account/telegram/link — completes a Login Widget redirect
- POST /account/telegram/unlink — removes the pairing

Transport security:

- every response carries the security headers: CSP locked to the app origin
  plus `https://telegram.org`, `X-Frame-Options: DENY`, `X-Content-Type-Options:
  nosniff`, `Referrer-Policy: no-referrer`; HSTS is added only when
  `SESSION_COOKIE_SECURE` is on
- `/login` and `/signup` are rate limited by an in-process sliding window
  (`app/web/ratelimit.py`), keyed on `X-Forwarded-For` (login also per
  username; a successful login clears its own key), answered 429 when spent.
  Login carries a **second window counted per address across every name**,
  checked *before* the per-user one, so a fresh username is not a fresh
  allowance; a refused attempt does not create the key it was refused on,
  which bounds the store
- an address that is answered 429 by any limit three times within an hour
  (at most one count a minute, so a burst of retries is one) is answered 403
  on every path for a day: `Blocklist` in `app/web/ratelimit.py`, applied by
  the `_block_abusers` middleware. The owner's addresses and probe secret
  (`leaves_no_trace`) are never counted, and an admin session gets through.
  The event stream's 429 (too many tabs of one person) is not counted.
  Like the limits it lives in memory, so a restart lifts every block
- state-changing form posts carry a CSRF token (`app/web/csrf.py`): the two
  anonymous forms use a double submit — a random value in the HttpOnly
  `platform_csrf` cookie echoed into a hidden field — and the session-backed
  forms (sign out, unlink) use an HMAC of the session token. A rejected
  anonymous submission re-renders the form with 400; a rejected session-backed
  one is plain-text 403.
- account and link changes are logged as audit events: sign-in, account
  creation, sign out, and Telegram linking and unlinking (the `manage`
  commands log theirs too)
- failed logins and the rate-limit rejections are logged; the username is
  written with `%r` because it is caller-controlled input
- usernames are restricted to `[A-Za-z0-9._-]`, max 32 characters, enforced at
  the one place they enter the system (`UsersRepository.create`) — which also
  caps what can ever appear in a log line spelling a username

Account administration lives on the command line, where a leaked credential is
handled without a browser: `python -m app.manage disable-user|enable-user`
flips `is_active` (and disabling revokes the account's sessions),
`reset-password` reads a new password with `getpass` and revokes sessions, and
`revoke-sessions` ends the sessions alone, and `reset-passkeys` removes the
passkeys and the sessions. None of them delete data. There is
deliberately no rename: an account's data is keyed by `web:<username>`, so a
rename would have to move rows across notes, reminders and clipboard and every
future plugin would have to join in — deferred until identity is anchored to a
stable key.

## Search engines

Since v0.103.1 every response carries `X-Robots-Tag: noindex, nofollow`
(`SECURITY_HEADERS` in `server.py`): the owner wants the site out of search,
reached only by the links the owner hands to recruiters. robots.txt and the sitemap
stay open on purpose, so a crawler can come back and read the header.

`robots.txt` and `sitemap.xml` are routes, not files: there is no `sitemap.xml`
on disk and `find` will not find one. Both are generated per request by
`_robots` and `_sitemap` in `app/web/documents.py`, from the same
`INDEXABLE_PATHS` tuple beside them.

**Adding a public page means adding its path to `INDEXABLE_PATHS` in
`app/web/documents.py`.** That is the one place to remember, and nothing will
tell you if it is forgotten: the page renders, every test passes, and the
crawler simply never hears about it.

Why generated rather than a file: the list of addresses would then live in two
places — the file and `PUBLIC_PATHS` — and drift, the way five hand-written
copies of the navigation once did. `lastmod` is today's date for the same
reason a static file goes stale without anyone touching it. The host name comes
from `PUBLIC_BASE_URL`, never from the `Host` header: the app sits behind the
reverse proxy, and that header is not the public name of anything.

The sign-in and registration pages carry `noindex`. The rest of the site needs
a session and gets nothing. A guest on `/` is redirected to `/about`; a
signed-in account gets the console there. The sign-in form still carries links
out to the public pages, and `tests/test_seo.py` covers the crawl path end to
end.

The domain itself still has to be registered with Google Search Console and the
sitemap submitted there; nothing in the code can do that part.

The share preview (`og:image`) is `/og-image.png`, the only binary asset in the
repository and the one thing a messenger commonly falls back to when there is no
image at all. It is drawn in `app/web/og-image.svg` and rasterised to
`og-image.png` (1200×630), because the parsers that render `og:image` do not
render SVG. Change the look in the SVG and re-render the PNG — never edit the
PNG by hand. Both the favicon and this image share one mark: a hub with modules
radiating off it, the platform's shape, not a chat bubble.

The `/about` hero is an SLA summary table in the markup: five invented
services with their totals and late counts in `data-total` and `data-late`,
bars drawn on an 80–100 % scale. `app/web/about_hero.js`, served at
`/about-hero.js`, adds the target slider: it recolours the rows below the
target, moves the target mark and rewrites the line under the table. Without
the script the table reads complete at the 90 % target.

`app/web/assets.py` reads the local page scripts at import and derives
`?v=` from the first 16 hex digits of each SHA-256 digest. Only a matching
URL earns a year of immutable caching. Bare URLs, stale versions and
`/sw.js` get the current bytes with `no-cache`. Template sources and plugin
scripts are cached on first use. Restart the process to pick up edits.
Rendered HTML, session data and nonces stay per request.

The public styles inline `almanac.css` (Onest, Literata, IBM Plex Mono).
Plugin styles inline `fonts.css` (Manrope and JetBrains Mono). The browser
selects the WOFF2 files by Unicode range. Assets served under `/fonts/`
are immutable for a year, so publish changes under new filenames.
Caddy handles compression.

## Navigation

On released documents without a session cookie, the deferred contact script
uses its response nonce to install a moderate Speculation Rules prefetch for
links to the other document in the same language. It skips Save-Data and
reported 3G or slower connections. Ordinary links and cross-document view
transitions work independently.

A document GET marked by Sec-Purpose or Purpose as prefetch skips the view
write and returns private, no-store HTML with a marker. The loaded script
reports a view to POST /contact only when the document runs, waiting for
activation if prerendered. This uses the existing JSON and rate checks and
accepts only released document paths. A blocked script or failed report
can leave a prefetched navigation uncounted.

One navigation, rendered into every page by `pages.nav()`, built from what the
plugins declare. Five hand-written copies of the menu block is how the one on
the spending page lost its link to the applications page while the one on
`/about` kept it: nothing but a copy to forget.

Rendered server-side rather than fetched, so the links are there with
scripting disabled. `GET /api/pages` existed to feed the fetched version and
was removed with it.

A `<details>` that opens itself. No state, and a menu that costs the same space
whether there are four sections or twenty. One tiny inline script (guarded by
the CSP nonce) closes it when the reader clicks anywhere outside it — a native
`<details>` has no such gesture, so without it a stray click leaves the menu
open until the toggle is pressed again.

Plugin pages sit in a nested `<details class="plugins">` («Плагины»), open
by click so it works on phones and without scripting; it is open when the
current page is one of them.

A guest is offered a different menu: the plugin pages point at the
demonstration's copies, because `/expenses` answers a visitor with a login
form. The demonstration is the only part of the site reachable without
signing in, so walking a reader from it into a wall is the last thing its menu
should do.

## The demonstration

`/demo` is the only part of the site reachable without a session, and it is
reachable because a reader from a résumé has no reason to register first.

A visitor is `web:guest:<token>`, built from a cookie and nothing else. Never a
row in `users`, so cleaning up is a delete by prefix. A username cannot
contain a colon, so the prefix cannot collide with an account by construction.

**The invariant: nothing in `app/web/demo.py` may resolve a session.** The
handlers take the identity from the cookie. If any of them reached for
`resolve_identity`, a visitor could run commands as a real account — the one
place on the site that must not be able to. A test reads the module source and
fails on the appearance of a call; it is crude and it is the cheapest guard
against a hole that would not otherwise show up as a failure.

**A page is published only if its plugin sets `demo = True`.** The default is
off and the default is the point: reaching a public URL without anyone
deciding it should is the mistake, and deciding is one line. Three places
honour it — `/demo` drops the page from its cards, a guest's menu omits it,
and `/demo/<page>` answers `404` — and the last is the one that matters,
because a link being absent does not make a page unreachable. The owner's own
menu and address are unaffected: private to the public, not gone.
Every plugin with a page whose job works for a guest sets it (see DECISIONS,
2026-11-13); today all but reminders, which a guest has nowhere to receive.

Namespaces are seeded on arrival, so `prune-guests` can run at any time. The
seed is the plugin's own `seed_demo`.

Two limits, and the reason for both is that **a namespace is defined by a
caller-controlled cookie**. The caps inside the plugins are therefore per
namespace — per visit, not per visitor, since minting a cookie costs nothing.
And a namespace is seeded on arrival, so a plain page load writes about two
dozen rows with no POST involved. Hence the rate limit, applied to the whole
demonstration rather than to the actions only, and keyed on the address rather
than the guest for the same reason. 200 an hour, which is about an order of
magnitude above a real visit.

Neither limit forbids anything. They raise the price of abuse, and that is
the right size of answer here — say so rather than claiming protection.

## Migrations and the dump

The scheduled `app.manage backup` keeps its dump on the host and, with
`BACKUP_PASSPHRASE` set, sends a copy sealed with symmetric gpg to every
active administrator with a linked Telegram chat (`app/db/offsite.py`). The
passphrase goes to gpg on stdin, the sealed file lives in a temporary
directory only while it is sent, and a failed copy makes the run exit 1 while
the local dump stays.

`app.manage notify-admins` sends stdin to the same chats (`app/admin_chats.py`).
It exists for host jobs that must run as root, such as the morning SSH digest
(`scripts/ssh-digest.sh`): the root side collects, the `automation` side sends,
and the application never gains root's access. The digest script is copied to
`/usr/local/sbin` by hand rather than run from the checkout, which
`automation` can rewrite. Shell pipelines in it avoid `head`: systemd
ignores SIGPIPE in services, so an early-closed pipe is an error there, not a
quiet exit.

`MigrationRunner` takes an optional backup manager. `app/main.py` passes one,
so a deploy carrying a migration dumps the database first; nothing is dumped
when nothing is pending. One dump per run rather than one per file, because
what is wanted on a failure is the state before any of them landed.

A failed dump **stops the run**. The database is not touched and the
application does not start. A host without `pg_dump` therefore cannot boot
once a migration is pending — the deliberate cost of not applying a schema
change with no way back.

Bound to `WEB_HOST` and `WEB_PORT`, defaulting to 127.0.0.1:8080.

## Deploy

A push to `main` runs ruff, a dependency audit and pytest on a runner and
then, if all pass,
`scripts/deploy.sh` on the host via `.github/workflows/deploy.yml`. The script pulls with `--ff-only`, runs
`uv sync --frozen --no-dev`, restarts the service and prints the journal tail
through the two sudo rules,
and prints the last 50 journal lines.

The audit is `pip-audit` over `uv export --frozen`, the lock file with hashes.
Pointed at `.venv` instead, pip-audit finds no packages and reports nothing.
Pull requests to `main` — Dependabot's weekly ones from `.github/dependabot.yml`
included — run the test job and never deploy.

Two things about it are easy to get backwards:

- **The restricted key is not the security boundary, and neither is branch
  protection.** The key is confined to one script, but that script is in the
  repository, so whoever can push to `main` can change it — and pushing code
  here already means that code runs on the server, because the deploy starts
  it. A ruleset on `main` refuses force pushes and branch deletion for
  everyone, the owner included, but it does not put a reviewer between the owner and the
  server, because there is no second reviewer and an author cannot approve
  their own pull request. The boundary is the GitHub account itself. Saying
  otherwise here would be the comfortable lie, and this file is what gets
  read when the comfortable version is more convenient.
- **The deploy runs as the user that owns the checkout**, not as root, which
  is why it needs no `chown` after the pull. Two steps are privileged — the
  restart and the journal read — and each is a sudoers line spelled out to the
  argument, with no wildcard.

  `automation` is deliberately not in `systemd-journal`. Membership is one
  command instead of a rule and grants read access to every log on the host,
  permanently. The two rules read one unit's last 50 lines and stop.

  sudoers matches arguments exactly, so `scripts/deploy.sh` and the rules in
  DEPLOYMENT.md have to agree on `-n 50`. A test checks it. Change one without
  the other and the deploy breaks, but in the runbook rather than in
  production.

The script pulls and then hands over to itself with `exec`, because the pull
can rewrite the file it is running. Bash reads a script by offset from an open
handle; a script that overwrites itself and gets shorter prints its first line
and stops. A deploy that does that pulls, syncs, never restarts, and reports
success. The re-open is guarded by an argument, and the pull sits inside the
guard so the second pass cannot reach it.

`pyyaml` is a dev dependency for one thing: parsing the workflow. A malformed
workflow is the quietest failure in the repository — nothing runs and nothing
says so. `tests/test_deploy_automation.py` reads both files, and checks the
script's *commands* rather than its text: the script explains `--ff-only` in a
comment, and a search over the whole file finds the explanation whether or not
the command is still there. Which is how an earlier version of that test
asserted a merge-prone pull was safe.

`automation` also needs its own SSH key for GitHub: the deploy runs `git pull`
as that user, not as root, so the key root already has does not help it. It is
a read-only deploy key — `git pull` only reads, and the server's write access
through root is not something to widen.

Server-side setup — the `automation` shell, the sudoers rules, the authorized_keys
line and the pinned host key — is in DEPLOYMENT.md, not here. It is not in the
repository because it is not in the repository.

## The administrative area

`/admin` is a sub-application in `app/web/admin.py` with a middleware in
front of it, and that shape is the point. The check is not a line in each
handler: a route added to the sub-application later is covered without
anybody remembering, and a route registered on the main application is simply
not under `/admin`. A check that has to be repeated per handler is a check
that eventually is not repeated.

**Not a plugin.** A plugin is a unit of user functionality with its own
commands, tables and page; this acts on the platform, across every plugin's
data, and belongs to the deployment. Putting it in `app/plugins/` would have
meant a plugin that touches tables it does not own and a `BasePlugin` flag
whose only job is to mark a page as privileged.

**One boolean, not a roles table.** There is exactly one question asked of it:
may this person open the pages that act on the platform rather than on their
own data. The console already answers for everything else — it is behind a
sign-in form, which is the "authorised user" role without the name. A second
kind of person can appear later, and the table can be added then, with
something to point at.

**Needs a passkey session.** The flag counts only in a session opened or
confirmed by a passkey; see Access control.

**Read from the database on every request**, not from the session, so
`revoke-admin` closes the door at once instead of at the next sign-in. That is
also why it leaves sessions alone: there is nothing to revoke.

**Both refusals copy the application rather than inventing.** No session: 303
to `/login`, the answer every other address gives. Session but no flag: 404,
the answer every address that does not exist gives. `/admin` is therefore not
a thing a request author can distinguish from a typo, and `/ADMIN`,
`/admin/` and `/admin/anything` are all refused as well.

**A guest is not an exception to handle.** A guest has no row in `users` and
so cannot hold the flag, and the administrative page is not on the
demonstration. Same arrangement one level down from `demo`: the link is in
the menu for whoever holds the flag and absent for everybody else, and hiding
a link is not what keeps the page closed.

### What lives under it

`/admin` leads to `/admin/status`, the overview: disk, memory and load from the
host, per-table row counts, and the newest backup. A landing page for an area
with one section is a page whose only content is a description of itself, and
its reader does not need it — now that there are three sections the overview is
the front door, the page that answers "is the platform healthy" without a
click.

The status page draws its frame once and its numbers from a JSON endpoint
(`/admin/status/data`) that a small script refreshes every thirty seconds, so
watching the disk does not mean reloading the page. The system figures come
from `app/web/system.py`, which reads `/proc` and `os.statvfs` rather than
`psutil` — a dependency for three numbers is not needed, and the sandbox
already keeps `/proc` readable. A figure that cannot be read is `None`, which
the page renders as `—`, never a fabricated zero.

The search is a GET and the actions are POSTs with a token. A search changes
nothing, and an address that can be bookmarked is worth more here than a POST
that cannot be.

Two things about the actions:

- **An administrator cannot disable their own account.** Otherwise the only
  place that could undo it is the one just locked. The flag survives, so
  `enable-user` from the host is the way back, but a mistake in here should
  not be what does it.
- **Nothing revokes sessions on disable.** A disabled account stops working
  on its next request, because that is checked on the way in.

The id in the action routes is matched against digits in the route itself, so
`/admin/users/alexey/disable` stops before a lookup rather than at one.

`UsersRepository.search` escapes the LIKE wildcards. Unescaped, a search for
`%` returns the whole table, and a search box that answers differently
depending on the punctuation of the query is not something anybody can reason
about later.

**One `CsrfSigner` for the whole web layer**, passed into the area rather
than built inside it. Two signers meant two secrets and two answers to the
same question, and the failure would have read as a forgery rather than a
wiring mistake. It also has to be the same across restarts: the secret comes
from `CSRF_SECRET`, and without it every form open at the moment a deploy
goes out is refused with `Форма устарела` and no visible reason.

**A refused CSRF token redirects; it does not answer 403.** A token belongs to
the session it was drawn for, so it stops matching the moment that session
ends — which happens on its own when somebody signs out in one tab and signs
back in, or signs in as somebody else. Nothing was forged and the reader did
nothing wrong, and the answer used to be one line of plain text on a black
background with no way out. The action is still refused; the browser is just
sent somewhere a fresh token is waiting, and the refusal is left in the log
where a reader will not mistake it for their own mistake.

### Visits

`/admin/visits` is a log of what happened on the public side: a view of a
public page, a sign-in, a sign-up, a click on a contact. Newest first,
filterable by page and, since v0.101.0, by source: `from=<tag>` keeps the rows
whose `visitor` hash has a row with that `campaign`, so a tagged arrival
brings its untagged later pages along. Only tags present in the log are
accepted; anything else shows the whole log.

**Page views.** The web app queues up to 256 views in memory, including
prefetch activations. One worker writes them in order via the synchronous
pool in a thread. It notifies admin pages after a successful write. Views
use enqueue time. Overflow drops the incoming view and logs a warning.
Cleanup allows five seconds to drain. Other events still write inline.

**Contacts.** `/contact.js` on `/about` and `/project` posts
`{"target": "telegram"|"email"|"github"}` to `POST /contact` when such a link
is clicked; it is recorded as kind `contact` with the target as its path and
the same visitor hash, so it lands in the reader's session. `/admin/sessions`
leaves contacts out of the route, shows them in their own column and counts
the sessions that reached one.

**Actions.** Since v0.99.0 the same script and endpoint record what a reader
does on those pages. A control with `data-track="<name>"` posts
`{"target": name, "page": location.pathname}`; Telegram and e-mail names are
contacts, the rest must be in `ACTION_TARGETS` (`app/web/documents.py`) with a
page from `LOCALIZED_DOCUMENTS`, and are stored as kind `action` with path
`<page>#<name>`. `copy-text` comes from the page's copy event and `read-end`
from the footer coming into view. A name is sent once per page view. Both
kinds are in `NOT_PAGES` (`visits_repo.py`), kept out of the page filter and
the route; `/admin/sessions` lists actions in their own column. A new tracked
control needs its name added to `ACTION_TARGETS`, or the server answers 400. `/contact` allows 120 posts an
hour per address, and its 429 is not a strike towards the day-long block.

**No address, and nothing that follows a stranger across days.** A demo
guest is recorded under a random token that resolves to no account. Since
v0.74.0 each row also carries what tells one visitor from another
(`app/web/visitor.py`): `visitor`, the first 12 hex of SHA-256 over a daily
salt, the address and the browser string; `agent`, a label such as
"iPhone · Safari"; `bot`, for crawlers, link previews, monitors and scripts;
and `campaign`, the `?from=` tag of a link the owner handed out. The salt
lives in `visit_salts`, one row for today, and older ones are deleted when a
new day's is made, so a hash says "same browser that day" and cannot be
recomputed from an address afterwards. The address and the full browser
string are never stored.

`/admin/sessions` groups the hashed rows of the last 30 days into sessions:
one browser's visits less than 30 minutes apart. One line per session: start,
duration, device, source (campaign tag first, then referrer), the route of
pages, and the accounts named. Bots are hidden unless asked for.

**The referrer is an origin, never a URL.** When a browser arrives across a
link it sends a `Referer` header, and the log keeps only the origin —
`https://example.com` — out of it. The path and query are dropped before the
row is written, so a search engine's referrer says which engine and not what
was typed into it. A direct visit, a bookmark, or a browser that withholds the
header leaves the column NULL, which reads as no referrer rather than as an
empty string that looks like one. The shortening lives in `_referrer_origin`,
one place, so every writer of a visit row passes through it.

**One writer, a middleware, not a line in each handler.** `_is_a_visit` says
what counts: a GET of a public page that answered 2xx or 3xx. The console is
deliberately left out — it is where the owner works, it would bury everything
else, and it is already known. Sign-in and sign-up are recorded by the
handlers that succeed at them, because the moment they happen is not the
moment the request arrives.

**A demonstration guest's identity comes from the handler, not from the
request.** The guest token is minted in the handler and set as a cookie in
the response; a first-time visitor has no cookie on the request either, so
reading it after the fact would mint a second token and file the visit under
a namespace that never existed. The handler leaves the identity on the
request, and the log reads it from there.

**The landing mints a guest too**, so one reader is one token from the front
door onwards. It used not to, so that somebody who only listed what there was
to look at would not leave a namespace behind — but a token is a cookie, and
namespaces are written by `_view`, which the landing does not call. Arriving
cost a cookie and a row and nothing else, while what it saved was nothing: the
arrival was filed as nobody and the same reader's next click under a token, so
one person was two rows with nothing joining them. Came and left without
clicking still shows afterwards — a token on `/demo`, appearing once, on its
own.

**Hiding the administrator asks who they are once, not once per row.** The box
drops the owner's own events, and the identity is the same for every row — so
it is resolved before the filter, outside it. Called inside, it was two
queries and two connections per row: four seconds at two hundred events, with
nothing on the page individually slow enough to notice.

**The exclusion is asked for in the query, not applied to the rows.** It used
to be a Python filter over the rows the page had already chosen, which put two
different numbers in the room: the rows on the page, and the rows the page was
cut from. The count and the table are now cut by the same line — `count` takes
the same exclusion as `recent` — so the total is the number of rows the log
holds for other readers, and it matches the table under it. The exclusion is
written `IS DISTINCT FROM` and not `!=`, because a visit by a reader with no
session has no identity at all and `NULL != 'web:somebody'` is not true in
SQL; that would have dropped every anonymous row from the count the moment
the owner asked to be hidden.

**The log is read a page at a time.** `page=2`, fifty rows to a page, and a
page number past the last is clamped to the last rather than answered with an
empty table — a stale link lands on real rows. The filter and the box travel
with the pager, because a reader who narrowed the log and then turned the
page expects to still be looking at the same narrowing.

**The count line says three things and all three are true:** how many events
the log holds, how many of them the filter keeps, and which of those are on
the screen. The filter's number only appears when it differs, because a page
with no filter has one total and not two of the same.

**Two ways out of the log, and both are compared on the way in.**
`VISIT_IGNORE_IPS` matches the address the reverse proxy wrote, which covers
the machine the owner browses from and nothing else. `VISIT_PROBE_TOKEN`
matches the `X-Platform-Probe` header, which travels with the request and so
covers work done from anywhere — an address filter alone is useless for that,
because measuring the site arrives from every address in turn. Both live in
`_leaves_no_trace`, which the view, sign-in and sign-up paths all ask.

Neither keeps a determined visitor out: the address list is a list, and the
token is a header anyone who has it can send. The log is not an audit trail
and was not built as one.

**Repeat visits are a query, not a column.** The table is an event log;
counting rows for a token answers "how often" without a second mechanism that
can disagree with the first.

**`prune-visits` from a timer, the same shape as `prune-guests`** — the
command is written, tested and documented, and the timer runs daily at 05:47
on the host. It is the only thing that removes from the table, which is
written on every public request.

### Feedback

`/admin/feedback` lists the guest book, newest first. The notes come from
`POST /feedback`, the one public route that writes, behind the footer button
of `/about`, `/project` and `/demo` (`app/web/feedback.js`).

- Text only, up to 2000 characters, kept in `feedback` with the page it came
  from; a page outside `INDEXABLE_PATHS` is stored as empty.
- JSON only: a form on another site cannot send it without a preflight that
  is never answered. Three notes per address an hour. A filled `trap` field
  is answered as success and dropped.
- Saved first, then sent in a background task to every active
  administrator through the `Notifier`, which reaches the linked Telegram
  chat. A failed or slow send costs the message, never the note or the
  visitor's answer.

### Settings, errors, announcements, tasks

- `settings` (`app/db/settings_repo.py`) holds the switches set on
  `/admin/settings`; a missing key is the `.env` or code default. One
  `SettingsRepository` instance is shared by the web server, the admin area
  and, through `PluginManager.switches`, the bot, cached in memory for ten
  seconds and refreshed at once on a write.
- A switched-off plugin is skipped by `find`, `find_by_page` and the page
  list; `execute` answers that the command is off. `system` cannot be turned
  off. Maintenance makes `execute` refuse everything and a web middleware
  answer 503 with `Retry-After` to all but administrators, leaving `/login`,
  `/admin`, `/health` and fonts open. Commands refuse for administrators
  too, since `execute` does not know who is asking.
- `ErrorLogHandler` (installed in `app/main.py`) writes ERROR records to
  `app_errors`, keeping the newest 500, for `/admin/errors`; a failed write
  is dropped rather than logged, which would recurse.
  aiogram's "Failed to fetch updates" is stored only when failures keep
  coming for five minutes (a gap over a minute starts a new outage), and
  then once per outage.
- Background workers (`reminders`, `todo`, `automation`) catch everything but
  cancellation around each pass and keep polling. The reminders worker logs a
  failure once per distinct error and a warning on recovery.
- The bot's `dp.error()` handler (`app/bot/error_handler.py`) logs the
  exception and answers the message with a fixed `FAILURE_REPLY`; handlers
  catch only `CommandError`, whose text is meant for the user. A
  `CommandError` that reaches the handler uncaught (the menu's read buttons
  during maintenance) is answered with its own text and not logged.
- `/admin/broadcast` sends through the `Notifier` to every active account it
  can reach (`Notifier.reachable`), one message per account: push when the
  account has devices, else its linked chat. Quiet hours hold it like any
  other notification. Bot users without a web account are not reachable: there
  is no list of them outside the plugin tables.
- A plugin's own bot handlers (`BasePlugin.router`) are wrapped by the manager
  in a middleware that refuses them while the plugin is switched off or the
  site is in maintenance, with the same texts as commands (`MAINTENANCE`,
  `DISABLED` in `app/plugins/manager.py`).
- Task buttons on `/admin/status` run a backup (`manual_…`), the demo
  cleanup and the visit pruning in a thread. The demo cleanup records its
  time under `demo.pruned_at`, which the demo block shows with guest counts
  per table from `demo_tables()`.
- `sessions` carries an `id`, the device label of the sign-in and
  `last_seen`, which the session lookup writes at most every five minutes.
  `/admin/users` lists only sessions used in the last 30 minutes, with a
  button that deletes one; an unexpired but idle cookie is not "active".

**Not here on purpose:** creating accounts and resetting passwords. A person
signs up, or resets their own password, through the ordinary forms. The CLI
commands for both stay for the cases where a browser is not available, which
is the reason they were written.

## Development rules

The working rules and the release order live in a local, untracked `CLAUDE.md`.

## Runtime

Application is launched in linux daemon with:
uv run python -m app.main

Production deployment uses systemd service on VPS.

Running it locally is the same command and carries one condition: the local
`.env` holds a **development bot token**, never the production one. Two pollers
on one Telegram bot fight, and the production bot stops fetching for as long as
the local process lives — which has happened once, and is why
`check-local-bot.sh` in the sibling `automation-platform.agent/` exists and should
be run first.
Setup and the rest of the local arrangement are in `DEPLOYMENT.md`.

## Tests

Run against a dedicated `automation_platform_test` database, with the schema
built once and emptied per test. Covers identity, command parsing, repositories,
migrations, plugins, the manager, notification channels, the web layer,
accounts and sessions, password hashing, and database backups.

Two modes, because hashing a password in every test was most of the wall clock
rather than anything the change under review touched.

**The suite runs at a cheaper scrypt cost than production.** The shipped one
is 2^17, which costs about a quarter of a second per hash, and at one account
per test it was most of the wall clock — the tests were measuring the password
module. `TEST_SCRYPT_N` in `tests/conftest.py` lowers it for every test, and
`test_passwords.py` keeps one test that hashes and verifies at the real figure,
because otherwise nothing would notice if the shipped parameters stopped
fitting in the memory `_derive` allows.

**The schema is built once for the session and emptied per test.** Nine
migrations applied per test measured 91 ms against 5 ms for TRUNCATE. The
tests that run the migrations themselves take a different fixture that hands
over a genuinely empty database, and `database_with_schema` rebuilds the schema
if it finds it gone, so one such test cannot leave the rest of the run
addressing tables that are not there.

**While working — run only what the change can break.** This is the targeted
run and it is the default during a sprint. Pick by area:

| Changed | Run |
|---|---|
| a plugin | its own `test_<name>_plugin.py`, plus `test_manager.py` |
| a repository | its own `test_<name>_repo.py` |
| a page or `/api/page/action` | `test_web_pages.py`, `test_seo.py`, `test_demo.py` |
| `BasePlugin`, the manager, routing | `test_manager.py`, `test_plugins.py` |
| the web layer or auth | `test_web.py`, `test_auth.py`, `test_web_pages.py` |
| a migration | `test_migrations.py` plus the repository that uses it |

Those three page files together run in about half a minute, against three
minutes for the whole suite. Rewording a template is not a reason to run all
of it — the count grows every sprint, and paying it on every small change is
how a two-minute suite becomes a five-minute one nobody runs.

**Before a commit — run everything.** `uv run ruff check . && uv run pytest`
with no selection. This is what catches a change
reaching something the targeted run never loaded, and skipping it because the
targeted run was green is exactly how a green suite stops meaning anything.

**After a full run, iterate on failures with `-x`.** The first failure is
usually the one that explains the rest; stopping there is faster than
collecting twenty red tests that share one cause.

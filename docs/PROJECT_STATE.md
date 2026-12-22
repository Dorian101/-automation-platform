# Project State

## Current version
v0.108.0

## Project goal
Automation Platform is a personal automation system built around an extensible plugin architecture, reachable over Telegram and a web interface.

The project goal is to provide a modular platform where new automation features can be added as independent plugins without changing the core application, and work identically on every transport.

## Current status
The platform is operational.

## Implemented:

- Telegram bot integration
- Plugin architecture
- Persistent storage
- Background tasks inside plugins
- Several working automation plugins
- plugin lifecycle management
- lifecycle logging
- global error handling
- status monitoring
- PostgreSQL migrations system
- automatic schema migration execution on startup
- migration history tracking
- database indexes on user_id columns
- context managers for safe connection handling
- shared Database instance across plugins
- automated test suite
- ruff linter
- web interface as second entry point
- transport-namespaced user identity
- transport-independent plugin commands
- notification channel layer
- database health endpoint
- shared-secret access control on the web interface
- rate limiting on the public forms
- security headers on every web response
- username restrictions and failed-login logging
- CSRF tokens on the state-changing forms
- audit logging of sign-in, sign-up, sign-out and Telegram link changes
- notification text withheld from the web logs
- account administration from the host (disable, enable, reset a password,
  revoke sessions)
- deployment runbook
- automatic deploy on push to `main`, over SSH from GitHub Actions, after ruff and pytest pass there
- an administrative area at `/admin`, one boolean on the account, granted from
  the host
- accounts, search by name, and enabling and disabling from there
- the visit log, and a test that keeps deployment details out of the repository
- the visit log stays cheap as it grows: hiding the administrator asks who the
  owner is once per page rather than once per row
- `VISIT_PROBE_TOKEN`, so the owner's own measuring from any address stays out
  of the visit log
- the visit log is read a page at a time — `page=2`, fifty rows to a page — and
  the filter and the box travel from page to page
- each visit records the referring site's origin (not the full URL) when the
  browser sent one, so the log answers "which site led here" without collecting
  a search query; a direct visit or a withheld header leaves it blank
- a status page at `/admin/status`: disk, memory and load from the host,
  per-table row counts, and the newest backup, all drawn once and refreshed by
  a JSON endpoint (`/admin/status/data`) rather than by reloading the page
- the public `/about` and `/project` lay out cleanly on a phone: the hero's
  chart drops below the headline instead of overlapping it, the architecture
  diagram scrolls horizontally rather than shrinking to nothing, and the
  project cards collapse to one column
- the hero chart runs once in about four seconds instead of nine
- the menu closes on a click anywhere outside it, not only on the toggle
- a plugin-page form submits on Enter from any of its fields, and a date field
  opens the browser's calendar on a plain click, not only on its icon
- open registration behind a single `SIGNUP_OPEN` flag: an invite code is no
  longer required, and whether the page exists is one boolean read once
- the Telegram bot offers its command set two ways: a permanent button row for
  the argument-less commands, and a native "/" menu (set at startup and again whenever
  /admin/settings changes which plugins are on) that names every enabled chat command with the form of its arguments
- the bot groups its buttons into three — commands with arguments, output, and
  help — and drives the argument-bearing commands through a short step-by-step
  flow: tap the command, then type each argument, with the running hint shown
  as the input field's placeholder rather than as chat noise; the state is kept
  in memory, so an unfinished entry resets on a restart and nothing else does
- a guest book on the public pages: a footer button on `/about`, `/project` and
  `/demo` opens a dialog, the text is kept in `feedback` and sent to every
  active administrator's linked Telegram chat; `/admin/feedback` lists it

## Deployment

A push to `main` runs `scripts/deploy.sh` on the host: `git pull --ff-only`,
`uv sync --frozen --no-dev`, restart, journal tail. No third-party action, no
self-hosted runner — the host carries one script and one key.

The deploy runs as `automation`, which owns the checkout, so a pull does not
leave root-owned files behind and no `chown` is needed. Two steps are
privileged, each a sudoers rule with every argument written out: the restart
and the journal read. `automation` is deliberately not in `systemd-journal`,
which would grant read access to every log on the host for ever.

The SSH key is confined to that one script by `command=` in `authorized_keys`,
with `no-pty` so it cannot open a shell that skips it. **That is not the
security boundary.** The script lives in the repository, so whoever can push
to `main` can change what it runs — and pushing code here already means it
runs on this server, because the deploy starts it.

**There is no separation of duties in this project, and the documentation does
not claim otherwise.** A ruleset on `main` refuses force pushes and branch
deletion for everyone, the owner included — a later collaborator, a token —
without anyone having to remember this file. It does not put a reviewer between the
owner and the server: an author cannot approve their own pull request, and
there is no second approver. So the honest boundary is the GitHub account.
The automation removes the waiting, not the permission.

The script pulls and then re-opens itself with `exec`, because the pull can
rewrite the file it is running and bash reads scripts by offset from an open
handle. A script that overwrites itself with a shorter one prints its first
line and stops — a deploy that pulls, syncs, never restarts, and reports
success. The pull is inside a guard so the second pass cannot reach it.

Server setup is in DEPLOYMENT.md and is not in the repository.

## Current architecture

Entry points

Telegram (aiogram)          Web (aiohttp)
     │                           │
     └──────────┬────────────────┘
                ▼
        PluginManager
                │
                ├── Command dispatch
                ├── Plugin lifecycle
                └── Plugin management
                        │
                        ▼
                    Plugins
              execute() — transport-independent
                        │
                        ▼
               Repository layer
                        │
                        ▼
                 MigrationRunner
                        │
                        ▼
                   PostgreSQL

Notification delivery

Plugin → Notifier → resolver picks the target → channel by kind
                        │
              ┌─────────┴─────────┐
        TelegramChannel        WebChannel
                                (stub)


## Core components

Core

## Responsibilities:

* application startup
* configuration loading
* logging
* Telegram bot initialization
* web interface initialization
* notification channel registration


## Plugin system

## Implemented:

* BasePlugin contract
* PluginManager
* plugin registration
* plugin metadata
* command metadata
* plugin lifecycle
* transport-independent execute()
* automatic command routing

Plugins implement `execute(command, args, identity)` and return a
`CommandResult`. They contain no transport-specific code. The platform
dispatches declared commands on every transport automatically.

`router()` is optional and reserved for handlers a command cannot express,
such as inline keyboards or file uploads.

## Plugin lifecycle:

startup()
    ↓
plugin works
    ↓
shutdown()

Plugins manage their own resources through:

* on_startup()
* on_shutdown()

The core application does not know plugin internals.

## Current plugins

System

Purpose:

* platform commands

Implemented:

* /plugins
* /help
* /status

⸻

Notes

Purpose:

* personal notes storage

Implemented:

* create notes
* persistent storage
* PostgreSQL repository
* read across a linked Telegram pair, from either transport
* /notes numbers the list, /del removes one, /clear removes all
* notes are addressed by position, never by row id
* deletion spans a linked pair too, so a visible note is removable

⸻

Reminders

Purpose:

* scheduled notifications

Implemented:

* create reminders
* /reminders lists the unsent ones, soonest first; /cancel removes one by
  its position in that list, addressed like a note — never by row id
* the due time is rendered in `DISPLAY_TIMEZONE`, not the host's clock: the
  box keeps UTC and the reader sees their own wall time, with the zone named
  (for this deployment, MSK)
* PostgreSQL storage
* background worker
* self-managed lifecycle
* delivered to the linked Telegram chat, not dropped in the browser
* a web reminder for an unlinked account is refused at create time — the
  person is told to link Telegram first, since WebChannel only logs and drops
* an undeliverable reminder is given up on after three passes rather than
  retried for ever; a raising delivery is retried indefinitely
* since v0.89.0 a page at /reminders («Напоминания»): add with date, time and
  repeat, upcoming list with «Удалить», and «Сработали за сутки» with snooze
* repeats: every day, weekdays, weekly, on the local wall clock; a delivered
  occurrence schedules the next one as a new row, never in the past
* snooze for 10 minutes, an hour or until 09:00 tomorrow, from the page and
  from buttons under the bot message; the bot may snooze only reminders of its
  chat or the linked account
* the bot and the page read reminders across a linked pair, like notes
* since v0.89.1 the Tasks board and the Reminders page refresh themselves
  every 10 s while visible and idle, and right after a refused action: with the
  site open on several devices, a stale board made actions on moved or deleted
  tasks fail with «Задача не найдена»
* since v0.89.2 a move or delete on the board shows at once, before the server
  answers, and is undone if refused; a background refresh that started before
  an action is discarded, so it cannot redraw the board in its old state
* since v0.90.0 live updates on every plugin page: a change made on another
  device, in the bot or by a background job (a reminder fired, an automation,
  a fetched bookmark title) reaches open pages of the same person within a
  fraction of a second over `/api/events`; a card's buttons lock while its own
  action is in flight
* since v0.90.1 nothing changes for a user: `app/web/server.py` is split into
  modules per area, the plugin page script into `app/web/plugin_page/*.js`, and
  each `v*` tag publishes a GitHub release listing its commits
* since v0.91.0 the console `/` (Telegram, devices, quiet hours) and the admin
  pages for users, visits, sessions, feedback and errors update live; an
  announcement reaches every active account, by push when it has the app and
  by Telegram otherwise; a plugin's bot buttons (snooze) answer «временно
  отключена» while the plugin is off and refuse during maintenance
* since v0.96.2 the bot's menu buttons answer «Сервис на обслуживании» during
  maintenance instead of «Что-то пошло не так» with a traceback in the
  journal, and the maintenance page says «Попробуйте позже» rather than
  promising a few minutes
* since v0.91.1 the admin pages refresh while their filter field has focus,
  and fall back to polling every 10 s where the event stream is buffered
* since v0.92.0 an account can add passkeys on the console; once it has one,
  the password is followed by a passkey prompt. Admin rights need a session
  confirmed by a passkey: an admin signed in with the password alone sees the
  console only, with a prompt to add a key
* since v0.93.0 an address that runs into a rate limit three times within an
  hour is shut out of the whole site for a day
* since v0.94.0 a click on Telegram, e-mail or GitHub on `/about` and
  `/project` is recorded in the visitor's session, and `/admin/sessions`
  shows it with the share of sessions that reached a contact; `/project`
  states its test functions, version, releases and time since the last
  deploy; every morning the app checks the certificate (<14 days), the domain
  (<30 days, by RDAP) and the disk (≥80%) and tells the admins only when
  something is wrong, with the dates on `/admin/status`
* since v0.94.1 nothing changes for a user: the live-update client is one
  shared script, a device dropped by push updates the console, and small
  duplicates are gone
* since v0.96.0 the public pages are redesigned after three design reviews:
  light ruled paper by default with a dark variant, Onest, Literata and IBM
  Plex Mono, one petrol accent, no mono caps labels, numbered kickers, orbits,
  hover fills or count-up figures. `/about` opens with name, role and stack,
  its SLA summary is a table with a target slider, contacts sit in the
  footer; `/project` groups the features and its "How it was built" section
  describes the rules, skills, hooks, sessions and connectors; `/demo` lists
  the sections as a table. A guest on `/` is sent to `/about`
* since v0.96.1 nothing new for a user: the public pages run up to 1600px
  wide and the headline is smaller, so the `/project` title fits in three lines

⸻

Collections (since v0.97.0, first sprint)

Purpose:

* a user builds their own small plugin from fields, without code: books to
  read, subscriptions, warranties, a health log

Implemented:

* a page at /collections listing the account's collections; up to 3 per
  person by default, 1–10 on /admin/settings
* a collection has a title and up to 20 fields of nine types: text, long
  text, number, money, date, yes/no, choice (up to 20 options), link, rating
  1–5; a field can be required; a dropped field hides its values and keeps
  them
* records: a form built from the fields, a table of the first six, edit and
  delete; up to 2,000 per collection
* not yet: board, chart, Telegram quick add, automation events and templated
  messages, templates, sharing

⸻

Snippets (since v0.79.0, replacing the clipboard plugin)

Purpose:

* moving code and long text between devices without Telegram's 4096-character
  limit and its markdown eating `||`, `**`, `~~`

Implemented:

* a page at /snippets: save a title and a text of up to 200 KB, kept byte for
  byte; open one, copy it to the device's clipboard, delete it
* the bot saves any UTF-8 text file sent to it (size checked before the
  download, binary and non-UTF-8 refused, the name stripped to its base);
  /snippets lists the last ten, /snippet_get N sends one back as a code block
  (entities, no markdown) or, past 3,500 characters, as a file
* the newest 100 per account; a linked pair shares the list
* /copy and /paste are gone; the `clipboard` table stays in the database
* since v0.80.0 "Скопировать" in the list copies straight away and shows a
  check mark on the button; "Открыть" opens the snippet for editing, with
  its title and text saved by one button

⸻

Bookmarks (since v0.85.0, page title «Ссылки»)

Purpose:

* links kept for later, saved by sending them to the bot

Implemented:

* any chat message that is not a command and carries a link (a `url` or
  `text_link` entity, in text or a caption, forwarded posts included) is
  saved; the rest of the text becomes the description. A message sent while
  the bot waits for a note or a reminder text still goes there
* the page title (og:title, else `<title>`) is fetched in the background; until
  then, or if the fetch fails, the domain stands in. The fetch refuses
  non-public addresses and ports other than 80 and 443, redirects included
  (see DECISIONS, "Fetch a saved link's title"),
  reads at most 256 KB in 8 s, three fetches at a time
* one link, one row: the address is normalized (scheme and host lower case,
  default port and trailing `/` dropped; `utm_*`, `fbclid`, `gclid`, `yclid`,
  `ysclid` and similar removed from the query, which is otherwise kept as
  written, fragment included); a repeat rises to the top and
  takes the new description if one was given; a linked pair shares the list
* a page at /bookmarks: add a link, copy it with the clipboard icon next to
  «Открыть», edit title and description, delete; /links in the bot lists the
  last ten. Since v0.100.0 there is no read mark: the owner opens a link many
  times, so the `is_read` column stays in the table unused
* the plugin is `bookmarks` in code because `links` already names the
  Telegram pairing
* saving without Telegram: an iPhone Shortcut posts to `POST /api/links`
  with `Authorization: Bearer <key>`; a key is made on the page, shown once,
  stored as a SHA-256, tied to the account row (gone with it, dead while it is
  disabled, deleted on a password change), at most 5 per account, revocable, last use shown. The route takes
  no cookie, is throttled per address (60 per 10 minutes, 10 wrong keys) and
  every answer carries `text` for the Shortcut to show
* on the demo: five sample links with titles; a guest's links get no title
  fetch (the domain stands in), at most 30, no keys, no live refresh (it
  would spend the guest's demo request allowance)
* a bookmarklet from `/links/save` opens a small window with the address and
  a description field; saving needs a click and the session's CSRF token, so
  a page that opens the window cannot save anything by itself

⸻

Subscriptions

* `/subscriptions` tracks weekly, monthly, quarterly and yearly payments in
  RUB, USD or EUR. Active entries are grouped by due date. Paused and
  archived entries have separate tabs.
* Automatic payments roll forward on the calendar. Manual payments stay
  overdue until confirmed. Only confirmation with a selected category posts
  an expense, using the actual rouble amount for foreign currencies.
* One reminder the day before, starting at 09:00 in the display time zone.
  The demo has three examples, a 25-entry limit and no notifications.

⸻

Expenses

Purpose:

* track personal spending, with the category list the account creates for
  itself

Implemented:

* a page of its own at /expenses, reachable without typing a command
* categories created, listed and retired from the page; no code change
* amounts are Decimal against a NUMERIC column, rounded only for display
* spent_at is the day the money was spent, so a month follows the spending
  and not the entry
* monthly breakdown by category, a bar chart and a figure table built from
  one aggregation, and a comparison against the previous month
* the date field follows the month on screen, and keeps a value the reader
  typed by hand
* web-only: the router refuses the command in a chat
* reads widen across a linked pair; writes do not
* since v0.76.0: categories are renamed and removed (archived) from a list on
  the page; an entry or an income opens in an edit form; the month's list
  holds every expense and income of that month and narrows to one category;
  incomes are `salary` or `other` (table `incomes`), and the totals add two
  results, salary less spending and all incomes less spending
* two screens of one page: entry (totals, forms, categories) and analytics
  (totals, chart, table, the month's operations), switched by a button; an
  edit opened from the operations stays on analytics
* a form sends the month on screen, so adding to another month stays on it
* adding the name of a removed category restores it with its spending; an
  amount is refused past two decimals or NUMERIC(12, 2), a note must be text;
  the category filter survives an edit or a delete

⸻

Applications

Purpose:

* track job applications and see where the pipeline narrows

Implemented:

* a page of its own at /applications, on the same base as the spending page
* statuses are a state machine: each stage declares which stages may follow
  it, the row's buttons are drawn from that declaration and the server
  enforces it, so a move that is not offered is a move that is refused
* the funnel is one group-by; each rung counts the stage and every stage
  after it, as a share of everything ever sent
* rejections are reported beside the funnel rather than drawn as a rung
* silence is counted only while an answer is outstanding, from five days;
  age stays on every row
* a date in the future is refused
* web-only; reads widen across a linked pair, writes do not

⸻

Tasks

Purpose:

* a personal to-do pile that stays readable as it grows

Implemented:

* a kanban board at /todo: three columns — todo, doing, done — drawn from the
  task's status; a card moves between columns rather than through a dropdown
* a task holds a text, a status, an optional priority (1–3, one highest) and
  an optional deadline; created_at is set by the database and never edited
* a card opens on click to reveal every attribute, each editable in place;
  empty priority and deadline show as empty and ready to fill
* the state machine is explicit: todo → doing → done with the reverse of each
  move allowed, and a jump over a status is refused
* sorting by priority, deadline or creation, applied across every column
* an overdue deadline is marked on the card
* deadlines notify through the platform's notification layer an hour apart,
  once per deadline, to the linked Telegram chat; an unpaired account is not
  reminded
* web-only; reads widen across a linked pair, writes do not
* the demonstration seeds an invented board — tasks across all three columns,
  mixed priorities and one overdue deadline — so a visitor sees the kanban
  working rather than an empty board
* since v0.77.0: the text and a description are edited in the opened card; a
  card has a step back as well as forward; finished tasks stay on the board
  for a week (`done_at`) and then move to an archive screen, where they can be
  brought back or deleted; a task can repeat daily, weekly or monthly, and
  finishing it adds the next one once (`repeated`), due one period on and
  never in the past
* since v0.77.1 a changed deadline is reminded again: moving `due_at` clears
  `notified_at`; saving the same date does not
* since v0.95.0 a deadline is reminded on its own morning: the hourly pass
  waits for 09:00 in `DISPLAY_TIMEZONE` and sends tasks due that day, once.
  Before, anything due within 24 hours of UTC was sent, so a task due
  tomorrow was pushed within the hour and one due today never. "Today" for
  `due_days`, the next copy of a repeating task and the overdue mark is read
  from the same clock

⸻

Automation

Purpose:

* rules "when — if — do" between plugins, assembled on a page, no code

Implemented (v0.78.0):

* a page at /automation in two steps: name, when and what; then the
  condition and the action's fields, with `{текст}`, `{сумма}`, `{категория}`
  filled from the event
* when: a task created, a task done, an expense added, or a schedule (daily,
  weekly on a weekday, monthly on a day, from an hour in DISPLAY_TIMEZONE,
  once a day, checked every five minutes)
* if: the text contains a word; the amount is above a number
* do: create a task (with a deadline in N days), add an expense to a
  category by name, send a Telegram message to the linked chat
* every run is logged with its result on a journal screen (the newest 200
  per account); a rule can be switched off or deleted
* a rule never runs twice in one chain and a chain stops at three rules
* the demonstration seeds three rules, one chain among them; guests are
  capped at 10 rules, and their Telegram action reports no linked chat

⸻

Files

Purpose:

* move a few photos or a short video between one's own devices through the
  site, or hand them over by a temporary public link

Implemented (v0.102.0):

* a page at /files for every account: pick, drag or paste (a pasted
  screenshot is named by the time); download and delete by hand
* every file is deleted 24 h after upload; 50 MB a file, 500 MB for the whole
  server; files live on disk in `FILES_DIR` (default `data/files`), not in
  the backups
* an admin with a passkey ticks files and makes a link `/s/<token>`: shown
  once, only its hash is stored, it lives as long as its files and can be
  switched off; the page has no script, previews images and video by their
  first bytes and offers everything else for download only
* 20 unknown links an hour per address, then 429
* on the demonstration since v0.103.0: a guest uploads up to 5 files of
  5 MB (50 MB for all guests), downloads only its own, makes no links; the
  daily demo cleanup and the sweep remove them

⸻

## Web interface

Guests on the public résumé and project pages can prefetch the other
document on navigation intent. Views count on opening. The console ships
its command list in the initial HTML and retains the commands API.

Public and plugin pages inline the font declarations. Local page scripts
use content versions with a year of browser caching. The server caches
template sources in memory. The console contacts Telegram for its login
widget only after a click on the link button.

Web login and registration share one scrypt worker with room for three
waiting jobs. A full queue returns 503 with Retry-After. Ordinary GETs
resolve the session once per request. The console reads the Telegram link
once. The server logs slow request and SQL timings and peak event loop lag.

Purpose:

* browser access to the same command set
* `/about` opens on a canvas animation of an invented SLA report (`app/web/about_hero.js`), then three case studies from the owner's work
* an address nothing serves answers a styled page, `templates/not_found.html`
* `/project` has a brief and an engineering reading depth with their own text, and runs fixed scenarios through the real code to draw their path
* pages with the menu change through a view transition
* `/about` saves as a two-page résumé through the print stylesheet, copies its contacts and shares its link; `/about` and `/project` carry JSON-LD
* the theme spreads from its button as a circle, the case figures on `/about` count up, blocks rise in on scroll, and the `/project` lens has a sliding plate
* the footers of `/about`, `/project` and `/demo` open a guest book dialog (`app/web/feedback.js`) that posts to `POST /feedback`
* the reading depths cross-fade, kanban cards fly to their new place, and copying a contact draws a check mark
* every page has a button for an optional light theme, remembered in the browser; dark is the default and the system theme is not followed
* the about page counts the owner's experience from `CAREER_START` and scrolls smoothly to its anchors

Implemented:

* GET /login, POST /login — sign in form
* GET /signup, POST /signup — registration; 404 while SIGNUP_OPEN is false
* POST /logout — ends the session
* GET / — HTML console
* GET /about, GET /project — static public documents, no session needed.
  `/project` carries an inline SVG diagram of the architecture: the page
  serves no static assets at all, so a picture on it is markup in the
  template. Its plugin list is checked against what `main.py` registers,
  because a picture cannot be checked the way a number can
* GET /favicon.ico, GET /favicon.svg — the tab icon, public and not counted as
  a visit. Served from `app/web/favicon.svg` with no `<link rel="icon">` in the
  templates: the documents are assembled in ten places, and the browser's
  own convention does the same job with none of them. Before this route
  existed the request was answered with a redirect to the sign-in form, so the
  tab showed a login screen
* GET /api/commands — plugin and command metadata
* the command list is rendered as clickable chips, not plain code. A command
  without an argument runs on the click; one with arguments reveals a form of
  labelled fields under its chip, whose values are joined into the same
  `args` string the bot takes. The fields come from `command_args`, a per-plugin
  declaration of `(type, label)` per command carried by `/api/commands`
* POST /api/command — command execution
* POST /api/page/action — a plugin page reporting what was done, answered
  with the page redrawn
* a route per plugin page (e.g. /expenses, /applications), built from what
  plugins declared
* GET /demo — public demonstration: landing, plugin pages and actions,
  reachable without a session
* GET /health — database health check
* WEB_HOST / WEB_PORT configuration

Demonstration:

* /demo and the pages of every plugin with `demo = True` (all but reminders
  since v0.98.0), and POST /demo/api/action are public; the rest still needs a session
* a visitor is `web:guest:<token>` from a cookie — never a row in `users`,
  never a password, never a session
* the landing issues that cookie too, so one reader is one token from `/demo`
  onwards rather than arriving unnamed and being named at the first click
* a guest namespace is seeded on arrival, so the cleanup can run at any time
* writes are capped per guest
* the page states that the data is invented
* /about links to it, so a reader arrives from a résumé without being asked
  to register
* `python -m app.manage prune-guests` deletes every guest namespace

Access control:

* reverse proxy terminates TLS and injects the X-Platform-Auth secret
* X-Platform-Auth shared secret, verified as middleware covering every route
* session cookie (HttpOnly, SameSite=Lax, Secure) issued at /login
* every route except the two auth pages, the two public documents (/about,
  /project) and /health requires a session
* WEB_HOST binds to loopback, port 8080 never exposed
* /login and /signup are rate limited: an in-process sliding window keyed on
  X-Forwarded-For (login also per username, cleared by a successful login),
  429 once the allowance is spent. Login carries a second window counted per
  address across every name, checked before the per-user one, so a fresh
  username is not a fresh allowance and a refused attempt does not create the
  key it was refused on
* every response carries the security headers — CSP restricted to the app
  origin plus https://telegram.org, X-Frame-Options DENY, nosniff,
  Referrer-Policy no-referrer; Strict-Transport-Security only when
  SESSION_COOKIE_SECURE is set
* usernames are restricted to [A-Za-z0-9._-], at most 32 characters, and
  failed logins are logged
* the state-changing forms carry a CSRF token (`app/web/csrf.py`): the two
  anonymous forms use a double-submit cookie (HttpOnly `platform_csrf`, echoed
  into a hidden field) and the session-backed forms (sign out, unlink) derive
  a token from the session; a forged anonymous submission re-renders the form
  with 400, a forged session-backed one is 403
* sign-in, account creation, sign out and Telegram link/unlink are written as
  audit events, and the text of a web notification is never logged

An account can be paired with a Telegram chat, stored in `telegram_links` and
one-to-one in both directions. The pair never moves data: web rows stay under
`web:<name>`, Telegram rows stay under `telegram:<id>`, and neither identity is
merged into the other.

From the console, through Telegram's Login Widget: the page shows either a
link button or the linked chat with an unlink button, never both. Requires
`TELEGRAM_BOT_USERNAME` and a domain registered with `/setdomain`; without
both, no button and no route.

Implemented:
- GET /account/telegram/link — verifies the signed payload, binds it to the
  browser that started the flow with a one-use nonce, rejects payloads older
  than TELEGRAM_LOGIN_MAX_AGE_SECONDS
- POST /account/telegram/unlink — removes the pairing
- verification errors are deliberately vague; the reason is logged instead
- re-linking to a different chat replaces the old one and logs it; re-linking
  to the same one is a no-op rather than an error
- a chat already held by another account is refused and named

Managed from the host with `python -m app.manage link-telegram <username>
<chat_id>`, `unlink-telegram <username>` and `list-links`, which is also the
way out when the browser cannot reach Telegram.

The pair also widens reads. `PersonResolver.identities()` returns the identity
plus whatever it is paired with, and the notes and clipboard plugins pass that
set to their repositories:

* notes are read across the pair in both directions, so a note written in the
  bot appears in the console and vice versa, as one list in real order
* writes stay under the identity that wrote them — the stored row still
  records where it came from, and unlinking is a single delete rather than a
  row-by-row move back
* the clipboard is one buffer rather than a history, so `/paste` reads across
  the pair and the last write wins whoever made it

An identity with no pair resolves to itself, so an unpaired deployment behaves
exactly as it did before.

Accounts are created either from the host with `python -m app.manage
create-user`, or through the sign-up page when `SIGNUP_OPEN` is set.
Passwords are stored as salted scrypt hashes; only the SHA-256 of a session
token is kept. Two web users cannot read each other's data.

Administration beyond creation is done from the host, where a leaked credential
is dealt with without a browser:

* `disable-user <username>` flips `is_active` off and revokes the account's
  live sessions; `enable-user` turns it back on. Sign-in and every request are
  already refused for an inactive account, so disabling takes effect at once.
* `reset-password <username>` reads a new password with `getpass` (never as an
  argument) and revokes every session, on the assumption that a password worth
  changing is a password worth assuming is known.
* `revoke-sessions <username>` ends every session without touching the
  password, which is the response when only a session leaked.

None of them delete data: a disabled account keeps its notes, reminders and
clipboard until it is enabled again. There is no `rename`: an account's data is
keyed by `web:<username>`, so renaming would have to move rows across notes,
reminders and clipboard, and every future plugin would have to remember to join
in. That is deferred until identity is anchored to something other than the
name.

Identity resolution lives in app/web/auth.py and maps the session cookie to
`Identity(WEB, username)`. That function remains the seam for user accounts —
no plugin or repository knows about any of this.

Deployment runbook: docs/DEPLOYMENT.md

⸻

## Notifications

Purpose:

* deliver a message to a user over the transport they arrived on

Implemented:

* NotificationChannel interface
* TelegramChannel — sends through the bot
* WebChannel — placeholder that logs the recipient and message length, never
  the text
* Notifier — routes by identity kind, and returns whether anything was sent
* LinkedChatResolver — a web account's notification is delivered to its paired
  Telegram chat; the only place where delivery crosses transports
* since v0.88.0 web push: "Уведомления" on the console enables push on this
  device (iPhone: from the home-screen app, iOS 16.4+; Mac: any tab), lists
  the devices with "Отключить" and has "Проверить". Devices first, Telegram
  only when there are none; reminders, task deadlines and automation messages
  all follow it. `/sw.js` only shows the notification and opens the site on a
  click; it caches nothing. Up to 10 devices per account, gone with it
* since v0.89.0 a push click opens the right place: a reminder opens
  /reminders, a task deadline opens /todo with that card expanded; an open
  window of the site is navigated rather than a new one opened
* since v0.95.0 web push is sent with `Urgency: high`, so a locked iPhone
  gets it at once rather than when power allows
* since v0.89.0 quiet hours per account («Тихие часы» on the console, in
  `DISPLAY_TIMEZONE`): any notification to the account, push or Telegram,
  waits in `held_notifications` and goes out within a minute after the window
  ends. The test push is sent at once

⸻

## Database

Current database:

* PostgreSQL
* common database.py for all plugins
* SQL migrations support
* context managers for connection safety
* shared Database instance across all components
* indexes on user_id columns for all tables
* user_id is TEXT namespaced as kind:id

Database schema:

sql/migrations/
├── 001_initial.sql
├── 002_add_indexes.sql
├── 003_user_identity.sql
├── 004_users_sessions.sql
├── 005_telegram_links.sql
├── 006_expenses.sql
├── 007_job_applications.sql
├── 008_admin_flag.sql
└── 009_visits.sql

Pattern:

Plugin
  │
  ▼
Repository
  │
  ▼
PostgreSQL

## Current state:

* Existing repositories use shared database helper for PostgreSQL connection.
* All repositories use context managers to prevent connection leaks.
* Database schema changes are managed through SQL migrations.
* Migrations run automatically during application startup.
* Applied migrations are tracked in schema_migrations table.
* Migrations are wrapped in transactions with rollback on failure.
* Timestamps use UTC consistently, written by the database's own clock
  (CURRENT_TIMESTAMP) on a host that keeps UTC, so the column carries no offset.

app/db/database.py

⸻

## Security

One round of manual review on 2026-10-17 covered the web layer, the
dependencies, and the Caddy and systemd configuration. Three of the findings
were worth the sprint:

* `aiohttp` was three advisories behind — request smuggling on a WebSocket
  upgrade, an out-of-bounds heap read in the C response parser, and compressed
  WebSocket frames accepted without negotiation. The C parser is built here,
  because the dependency asks for `speedups`, and the read is on the path that
  talks to Telegram, so it was live rather than theoretical. Fixed in 3.14.5.
* The login rate limit keys on address *and* username, and it runs before the
  password is checked, so a fresh name was a fresh allowance and one address
  could try names for ever. Every attempt costs a scrypt at N=2^17, measured at
  0.258 s, deliberately, so that a missing account and a wrong password take the
  same time. Fixed with a second window counted per address across every name,
  checked *before* the per-user one — which also stops a refused attempt
  creating the key it was refused on, and so bounds the limiter's key space.

  The reported consequence was memory rather than time, and that did not hold:
  `verify_password` is synchronous inside an asynchronous handler, so it blocks
  the event loop, and six concurrent attempts ran strictly one after another
  rather than in parallel. The cost is therefore serialized too — the exposure
  was CPU time, each attempt freezing the whole site for a quarter of a second,
  not a peak of 128 MiB per request.
* `systemd` ran the service without sandbox directives, which decides how far a
  compromise reaches. Applied as a drop-in and checked against the running
  process rather than the file; the backup and both cleanup units carry the
  same directives since v0.71.0.
* The host took root password logins with no firewall and no ban on guessing.
  SSH is keys only, ufw allows 22, 80 and 443, and fail2ban bans repeated SSH
  failures (DEPLOYMENT.md, Host hardening).
* Backups lived only on the database's own disk. Each scheduled backup now
  also goes, gpg-encrypted, to the administrators' Telegram chats when
  `BACKUP_PASSPHRASE` is set.
* Nobody saw what SSH was facing. A root timer now sends the administrators a
  morning digest of refused logins, successful logins and fail2ban bans
  (`scripts/ssh-digest.sh`, installed by hand; `app.manage notify-admins`).
* The release rule's audit, `pip-audit --path .venv`, checked no packages at
  all. CI now audits the lock file on every push and pull request, and
  Dependabot opens weekly update pull requests; all locked packages were
  brought to their latest versions in v0.73.0.

* `script-src` carried `unsafe-inline`, which turns any escaping mistake
  anywhere in the layer into script that runs. It now carries a per-response
  nonce instead. Hashes were the tidier shape and would not work: the console's
  script holds the page path and the action URL, which change per plugin, so its
  content is not constant. The templates ask for the nonce by placeholder and one
  middleware writes the same value into the body and the header, because the
  ten places a document is assembled should not each be handed it.

  `style-src` keeps `unsafe-inline` on purpose — an inline style executes
  nothing, and the stylesheets here are inlined because nothing is served as a
  file.

* The CSRF cookie was sent without `Secure` while the session cookie obeyed
  `SESSION_COOKIE_SECURE`. The justification in the code was that a plain-http
  deployment would keep working, which does not hold: a browser will not accept
  a Secure cookie over http, so the session could not be established there
  whatever that cookie did. It now follows the session. The demonstration's
  guest cookie stays insecure, because it is the one cookie here with no
  session behind it and marking it Secure would break the demonstration over
  http for nothing.

Sessions were reviewed and left alone, which is a decision rather than an
omission. There is one row per *sign-in*, not per device, and nothing revokes
the older ones: at the review on 2026-10-17 there were nine live sessions
across two accounts, from nine sign-ins in a month. What the finding asks for
is therefore mostly already true or not worth
having — the token is minted anew on every sign-in, `revoke-admin` closes the
door at once because the flag is read from the database per request, an idle
timeout does not help against a thief who uses what they took, and the rows
are cleaned whenever a session is created. A cap on sessions per user would
evict real devices rather than a thief, and there is no account to log out: no
one has got in.

The limiter also gained a ceiling on stored windows. It is a backstop, not the
fix: the docstring had claimed the store was bounded by the limits, which held
per key and not across keys, since a key is caller-supplied and login folded a
username into it.

Findings that are code properties but not live risks, and why: the transport
secret check answers 401 without the secret, so it is set and active — it would
only open if the variable were forgotten. Caddy's admin API listens on loopback
only. Caddy moved from the distribution package to the official repository,
2.6.2 to 2.11.7, which was worth doing for the same reason: the advisories are
about Windows `file_server`, file matchers and `rewrite`, none of which this
Caddyfile uses, but a reverse proxy in front of the whole site should not be
five minor releases behind.

`VISIT_PROBE_TOKEN` is a secret that can keep a request out of the visit log,
and it is worth naming as what it is: anyone holding it can hide, and a header
is no secret against someone determined to send one. It is set on this
deployment, and it is not a way to refuse a visitor — the log was never an
audit trail. What it is for is keeping the owner's own measuring out of a
count that answers one question, and an empty value trusts nothing, so a
deployment that never sets it records everything as before.

## Current limitations

* Since v0.103.1 the whole site answers `X-Robots-Tag: noindex, nofollow`;
  pages already in Google drop out as they are recrawled.

* Since v0.102.1 every 404 page goes through `responses.not_found()`, the
  public address is `Config.PUBLIC_BASE_URL`, and the /project diagram shows
  all eleven plugins in two rows; since v0.103.2 the arrows meet a bus above
  and below the rows instead of a single plugin cell.

* Since v0.101.0 `/admin/visits` filters by source: `?from=hh` shows every
  row of each browser that arrived with that tag on the same day, the pages
  it went on to as well, since they no longer carry the tag. The hash changes
  at midnight UTC, so a reader who comes back the next day without the tag is
  not included.

* Since v0.100.0 a page table may set `compact`, and a column `nowrap` and
  `copy`: from 900px the row's buttons, the date and the link with its copy
  icon stay on one line; /bookmarks uses it, rows went from 86 to 50–63 px.

* Since v0.99.0 `/admin/sessions` shows what a reader did on `/about` and
  `/project`: saved the PDF, shared, opened the demo or the feedback form,
  switched the reading depth, ran a trace scenario, copied text, reached the
  footer. Copy buttons for Telegram and e-mail count as a contact. Each action
  is sent once per page view; the copied text itself is not kept. Plugin
  input fields no longer offer earlier entries from the browser.
  The menu's «Платформа» leads a guest to `/login`, not to `/`, which since
  the root went to `/about` had sent the guest straight back to the résumé.

* Since v0.98.0 snippets and collections are in the demo. A guest gets three
  sample snippets and a «Книги» collection with five records; a guest may keep
  20 snippets of at most 20 KB and 50 records per collection. Reminders stay
  out: a guest has nowhere to receive one.

* Since v0.97.1 after a UI audit: a long word with no spaces wraps instead of
  widening the /todo board or pushing table buttons off screen, row buttons
  wrap at tablet width, the card's save button is styled, the header buttons
  share one height, tool buttons have a gap, a collection screen's heading
  names the collection, operation and application dates read DD.MM.YYYY, shares
  use a decimal comma, the spend edit form is set apart from the chart, a new
  task defaults to medium priority, and the /about report's count column fits
  its heading.

* Since v0.84.0 /about and /project are translatable: their texts live in
  `app/web/locales/{ru,en}.json`, the templates hold `{{key}}` markers, and
  `/en/about` and `/en/project` serve the English version. Page scripts read
  their strings from a JSON block the theme head injects for the page's
  `<html lang>`. English is not released yet: only administrators get the
  EN / RU switch and the `/en/` pages (everyone else gets 404), and the
  sitemap, robots.txt and hreflang list released languages only — adding
  `"en"` to `i18n.RELEASED` opens it. On phones, form fields now share a row
  where two fit, buttons keep their own width, and admin tables turn into
  labelled cards instead of scrolling sideways.
* Since v0.83.0 plugin pages are laid out for phones below 40rem: the header
  is one row (the "signed in as" line is hidden), form fields and buttons are
  full width with 16px text, touch targets are 44px, bar charts and the funnel
  put the label above the bar, and tables turn each row into a card with
  labelled values. The site is installable: `/manifest.webmanifest` with PNG
  icons (`app-icon.svg` is the source), linked from every page through the
  theme head; it opens `/` in a standalone window. No service worker and no
  offline mode.
* Since v0.82.0 every deploy is checked on the host after the restart:
  `manage.py verify` polls `/health`, runs all `/project/trace` scenarios and
  each enabled plugin's page or `check` command, and a failure turns the
  deploy job red (no rollback). Plugin registration lives in
  `app.main.build_manager`, shared by the service and the check; a test fails
  when a plugin in `app/plugins` is not registered there or has neither a page
  nor a `check`. Records of a linked web + Telegram pair can now be edited and
  deleted from either side: tasks, expenses, incomes and applications joined
  notes, snippets, rules and categories. New records still belong to the
  identity that created them; reminders are still per identity.
* Since v0.81.0 plugins declare their own tables (`tables`), and the admin
  status page and the demo cleanup read them instead of lists in the web
  layer; the status page now also counts tasks, incomes, expense categories,
  rules and rule runs. Form errors carry `role="alert"`, copy confirmations
  are announced to screen readers, the feedback dialog has a name, and the
  untitled sections of /about and /project read as headings. The /about hero
  plays in 4.8 s instead of 5.4 s. New tests cover CSRF refusal on every admin
  action, the rate-limit window lifting, a failed migration rolling back,
  failing automation rules and files sent to the bot.
* Since v0.80.4 the reminder and deadline workers keep polling after a failed
  pass instead of stopping until a restart. The reminders worker stores a
  failure once per distinct error and logs a warning when it recovers. Left
  for later: a reminder whose delivery raises was logged on every
  30-second pass; since v0.97.1 it is logged once per reminder and distinct
  error.
* Since v0.80.4 the bot answers "Что-то пошло не так" when a handler fails
  with anything but a `CommandError`, instead of showing the exception text
  in the button flow or staying silent elsewhere.
* Since v0.80.4 `/api/command` answers 400 to a JSON body that is not an
  object, and the sign-in pages' buttons, field edges and prose links meet
  WCAG AA contrast in both themes.
* Since v0.80.3 the engineering view of /project covers automations,
  snippets, the admin area, the demo's limits, the release order, speed and
  monitoring, and security updates; the claim that nightly dumps go to
  Telegram is gone, since that copy is switched off. The diagram lists eight
  plugins, automation included.
* Since v0.80.2 security updates are watched: a daily pip-audit in CI,
  Dependabot security updates, and on the host Livepatch, a reboot at 04:00
  Moscow time when one is needed, Caddy in the automatic updates and a daily
  check that writes to the administrators only when something is off. The
  host part is set up by hand as root; see DEPLOYMENT.md, "Security updates".
* Since v0.80.1 `/admin/errors` leaves out Telegram polling failures that
  recover within five minutes; an outage longer than that is stored once.
  The service journal still has every attempt.
* Since v0.75.2 `/fonts/*` is cached for a year (`immutable`) instead of a
  day, so a changed font or `fonts.css` must ship under a new file name.
  Response compression is Caddy's `encode zstd gzip`, a line in the server's
  Caddyfile (see DEPLOYMENT.md), not application code.
* Since v0.75.0 the admin area changes and reads what used to need SSH:
  `/admin/settings` (maintenance, open registration, plugins on or off, the
  feedback and demo limits), `/admin/errors` (the application's ERROR
  records), `/admin/broadcast` (a message to every reachable active account, push first),
  task buttons and a demo block on `/admin/status`, and the sign-ins used in
  the last 30 minutes with an end button on `/admin/users` (v0.75.1: only
  those in use, not every unexpired cookie). Since v0.97.1 switching a plugin off also
  refreshes the Telegram "/" command menu.
* Guests' rows in `tasks` were never cleaned up: the table was missing from the
  demo cleanup list. Fixed in v0.75.0.
* Since v0.74.0 a visit carries a daily visitor hash, a device label, a bot
  flag and a `?from=` tag, and `/admin/sessions` reads the log as sessions.
  The hash changes every day by design, so a returning visitor is a new one
  tomorrow, and two people behind one address with the same browser look
  like one.
* A visit is recorded without an address, deliberately. That leaves the owner's
  own checking indistinguishable from a stranger's in the log, so
  `VISIT_IGNORE_IPS` drops those requests on the way in — but only for the
  addresses listed. Traffic from an address not on that list still counts as
  somebody else's, and a residential address that rotates silently drops out of
  it. The counts are honest about external visitors and approximate about the
  owner, and there is no way to make that exact without storing something the
  log was built not to store.
* `VISIT_PROBE_TOKEN` covers the part an address cannot: work done against the
  site from somewhere else, which arrives from every address in turn and is on
  none of the lists. It is a header, so it is only as private as the requests
  carrying it — anyone who has the value can keep themselves out of the log,
  and a browser cannot be made to send it. It is for the owner's own
  measuring, not a way to refuse a visitor.
* Sign-up, when it is open, is open to everyone with no approval step or
  invite gate behind it — `SIGNUP_OPEN` is a binary on/off. Anyone who reaches
  the form can join.
* Web notifications are still dropped rather than delivered, but only for an
  account that has not linked Telegram. A linked one reaches its chat, and a
  reminder for an unlinked one is refused at create time rather than dropped
  silently.
* Telegram linking needs a domain registered with BotFather, so it cannot be
  tried on localhost — the button stays hidden until that is done.
* /clear removes every note at once with no confirmation, which is right for a
  single-user tool and wrong the day there is a second one.
* A web account cannot be renamed: its data is keyed by the username, so a
  rename would have to move rows across every table that stores a `user_id`.
* No external integrations. The demonstration is the only thing that writes
  without a session, and it is capped and rate limited rather than closed.
* Web console is functional but minimal.
* The demonstration namespace is pruned by a systemd timer on the host, daily
  at 05:23, and the visit log by another at 05:47. This is a place where the
  repository and the machine can disagree, and it did — see the note below
  about what the docs miss.
* Guest writes are capped (12 categories, 100 expenses, 30 incomes, 25
  applications), and
  the whole demonstration is rate limited to 200 requests an hour per address.
  Neither is a wall: a visitor with proxy addresses gets past the limit, and
  the caps are per namespace, so a determined attacker can still add rows.
  Both raise the price rather than forbid it, which is the right size of
  answer for a personal site and should be said as such.
* The interface is Russian and there is one language, not a switch. Adding a
  second means an i18n layer that does not exist yet; the strings are already
  in one place per template, which is what such a layer would need.
* `app.manage` output is still English on purpose — it is read in a shell and
  in the journal, not in a browser.
* A migration is applied only after a dump, and a failed dump stops the
  application from starting. A host without `pg_dump` therefore cannot boot
  once a migration is pending.
* Routes are registered once, when the application is built, from the plugins
  present at that moment. A plugin registered afterwards has a menu entry but
  no address. Only reachable by a test today; it would matter for anything
  that loads a plugin at runtime.
* Database access uses psycopg pools sharing one `DB_POOL_MAX_SIZE` cap.
  Session and user reads on protected GETs and localized documents use an
  async pool when capacity permits. SSE keeps checking for revocation.
  Page views go through a bounded background queue. Sign-ins, sign-ups,
  contacts and actions still write inline.
  Both pools open connections on demand, so a request reuses a
  connection instead of opening one — the fix to the visit-log page's
  four-second, four-hundred-connection read was to pool, on top of asking
  once rather than once per row.

## Potential tasks:

Kept outside the repository since v0.102.1, in the owner's private task
tracker, so this file no longer lists them.

On the documents themselves: `PROJECT_STATE.md` is edited at the end of a
sprint, which means it describes the code as of that moment and nothing about
the machine. Two entries here had already gone false — the applications plugin
was listed as unbuilt, and the guest cleanup as never scheduled — and neither
was caught by a test. The public page `/project` had gone false the same way,
and more visibly. Anything that depends on the host (a timer, an env var, an
installed binary) is a claim that can rot silently; check it against the server
before trusting it.

⸻

## Development rules

The working rules and the release order live in a local, untracked `CLAUDE.md`.

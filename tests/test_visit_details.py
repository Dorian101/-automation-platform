"""Telling visitors apart without keeping who they are, and the sessions view."""

import asyncio
import threading
from datetime import datetime, timedelta

import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.db.visits_repo import Visit, VisitsRepository
from app.web import visitor
from app.web.admin import SESSION_GAP_MINUTES, _sessions
from tests.conftest import TEST_USERNAME, wait_for_views, with_passkey

IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
)
WINDOWS_CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)
TELEGRAM_IN_APP = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like "
    "Gecko) Chrome/130.0 Mobile Safari/537.36 Telegram-Android/11.2.1"
)


class TestDescribe:
    @pytest.mark.parametrize(
        ("agent", "label"),
        [
            (IPHONE, "iPhone · Safari"),
            (WINDOWS_CHROME, "Windows · Chrome"),
            (WINDOWS_CHROME + " Edg/130.0", "Windows · Edge"),
            (WINDOWS_CHROME + " YaBrowser/24.1", "Windows · Яндекс Браузер"),
            ("", "—"),
        ],
    )
    def test_labels(self, agent, label):
        assert visitor.describe(agent) == label

    @pytest.mark.parametrize(
        "agent",
        [
            "TelegramBot (like TwitterBot)",
            "Mozilla/5.0 (compatible; Googlebot/2.1)",
            "Mozilla/5.0 (compatible; YandexBot/3.0)",
            "WhatsApp/2.24.1 A",
            "curl/8.4.0",
            "python-requests/2.32",
            "",
        ],
    )
    def test_robots(self, agent):
        assert visitor.is_bot(agent)

    @pytest.mark.parametrize("agent", [IPHONE, WINDOWS_CHROME, TELEGRAM_IN_APP])
    def test_people(self, agent):
        """Telegram's in-app browser is somebody reading, not a preview."""
        assert not visitor.is_bot(agent)


class TestFingerprint:
    def test_same_browser_same_day(self):
        assert visitor.fingerprint(b"s", "192.0.2.0", IPHONE) == visitor.fingerprint(
            b"s", "192.0.2.0", IPHONE
        )

    def test_another_day_another_hash(self):
        assert visitor.fingerprint(b"monday", "192.0.2.0", IPHONE) != (
            visitor.fingerprint(b"tuesday", "192.0.2.0", IPHONE)
        )

    def test_another_browser_another_hash(self):
        assert visitor.fingerprint(b"s", "192.0.2.0", IPHONE) != visitor.fingerprint(
            b"s", "192.0.2.0", WINDOWS_CHROME
        )

    def test_it_is_short_and_carries_no_address(self):
        value = visitor.fingerprint(b"s", "192.0.2.0", IPHONE)

        assert len(value) == visitor.FINGERPRINT_LENGTH
        assert "192.0.2.0" not in value


class TestSalt:
    def test_one_salt_per_day_and_yesterdays_is_gone(self, database_with_schema):
        repo = VisitsRepository(database_with_schema)
        with database_with_schema.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO visit_salts (day, salt) VALUES "
                    "(CURRENT_DATE - 1, 'old')"
                )
            conn.commit()

        first = repo.daily_salt()

        assert VisitsRepository(database_with_schema).daily_salt() == first
        with database_with_schema.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM visit_salts")
                assert cur.fetchone()[0] == 1


@pytest.fixture
async def client(manager, database_with_schema, web_server_factory):
    server = web_server_factory(manager, database_with_schema)
    app = server.build_app()
    app.on_response_prepare.append(wait_for_views)
    test_client = TestClient(TestServer(app))
    await test_client.start_server()
    yield test_client
    await test_client.close()


def _log(database):
    return VisitsRepository(database).recent()


class TestRecording:
    async def test_a_visit_carries_its_details(self, client, database_with_schema):
        await client.get("/about?from=HH", headers={"User-Agent": IPHONE})

        row = _log(database_with_schema)[0]

        assert row.agent == "iPhone · Safari"
        assert row.bot is False
        assert row.campaign == "hh"
        assert len(row.visitor) == visitor.FINGERPRINT_LENGTH

    async def test_one_browser_one_hash(self, client, database_with_schema):
        await client.get("/about", headers={"User-Agent": IPHONE})
        await client.get("/project", headers={"User-Agent": IPHONE})
        await client.get("/about", headers={"User-Agent": WINDOWS_CHROME})

        hashes = [row.visitor for row in _log(database_with_schema)]

        assert hashes[1] == hashes[2] != hashes[0]

    async def test_a_preview_is_marked(self, client, database_with_schema):
        await client.get(
            "/about", headers={"User-Agent": "TelegramBot (like TwitterBot)"}
        )

        assert _log(database_with_schema)[0].bot is True

    async def test_a_strange_tag_is_ignored(self, client, database_with_schema):
        await client.get("/about?from=<script>", headers={"User-Agent": IPHONE})

        assert _log(database_with_schema)[0].campaign is None


def _visit(minute, who="a", path="/about", bot=False, identity=None):
    return Visit(
        at=datetime(2026, 11, 3, 10, 0) + timedelta(minutes=minute),
        kind="view", path=path, identity=identity, visitor=who, bot=bot,
    )


class TestGrouping:
    def test_a_long_pause_starts_a_new_session(self):
        found = _sessions([
            _visit(0), _visit(5), _visit(5 + SESSION_GAP_MINUTES + 1),
        ])

        assert [len(session.visits) for session in found] == [2, 1]

    def test_two_browsers_at_once_stay_apart(self):
        found = _sessions([_visit(0, "a"), _visit(1, "b"), _visit(2, "a")])

        assert [len(session.visits) for session in found] == [2, 1]


class TestTheSessionsPage:
    @pytest.fixture
    async def admin(self, client, login, create_user, users):
        account = users.get_by_username(TEST_USERNAME)
        users.set_admin(account.id, True)
        await login(client)
        with_passkey(client, users)
        return client

    async def test_bots_are_hidden_until_asked_for(self, admin):
        await admin.get("/about?from=hh", headers={"User-Agent": IPHONE})
        await admin.get("/project", headers={"User-Agent": IPHONE})
        await admin.get("/about", headers={"User-Agent": "curl/8.4.0"})

        body = await (await admin.get("/admin/sessions")).text()

        assert "/about &rarr; /project" in body
        assert '<span class="badge on">hh</span>' in body
        assert "бот</span>" not in body

        with_bots = await (await admin.get("/admin/sessions?bots=1")).text()

        assert "бот</span>" in with_bots

    async def test_it_is_for_administrators_only(self, client):
        response = await client.get("/admin/sessions", allow_redirects=False)

        assert response.status == 303


class TestContacts:
    async def test_a_click_is_recorded_in_the_visitors_session(
        self, client, database_with_schema
    ):
        await client.get("/about", headers={"User-Agent": IPHONE})
        response = await client.post(
            "/contact", json={"target": "telegram"}, headers={"User-Agent": IPHONE}
        )

        rows = _log(database_with_schema)

        assert response.status == 200
        assert rows[0].kind == "contact"
        assert rows[0].path == "telegram"
        assert rows[0].visitor == rows[1].visitor

    async def test_an_unknown_target_is_refused(self, client, database_with_schema):
        response = await client.post("/contact", json={"target": "<b>x</b>"})

        assert response.status == 400
        assert _log(database_with_schema) == []

    def test_a_contact_is_not_a_step_of_the_route(self):
        contact = Visit(
            at=datetime(2026, 11, 3, 10, 1), kind="contact", path="email", visitor="a",
            identity=None,
        )
        session = _sessions([_visit(0), contact, _visit(2, path="/project")])[0]

        assert session.contacts == ["email"]
        assert [v.path for v in session.visits if v.kind == "view"] == [
            "/about", "/project"
        ]


class TestConversionsOnTheSessionsPage:
    async def test_the_session_shows_its_contact(
        self, client, login, create_user, users
    ):
        await client.get("/about", headers={"User-Agent": IPHONE})
        await client.post(
            "/contact", json={"target": "email"}, headers={"User-Agent": IPHONE}
        )
        users.set_admin(users.get_by_username(TEST_USERNAME).id, True)
        await login(client)
        with_passkey(client, users)

        body = await (await client.get("/admin/sessions")).text()

        assert '<span class="badge on">email</span>' in body
        assert "с контактом: <b>1 (" in body


async def test_contacts_are_not_offered_as_pages(client, database_with_schema):
    await client.get("/about", headers={"User-Agent": IPHONE})
    await client.post("/contact", json={"target": "github"})

    assert VisitsRepository(database_with_schema).paths() == ["/about"]


class TestActions:
    async def test_an_action_is_recorded_with_its_page(
        self, client, database_with_schema
    ):
        await client.get("/about", headers={"User-Agent": IPHONE})
        response = await client.post(
            "/contact",
            json={"target": "pdf", "page": "/about"},
            headers={"User-Agent": IPHONE},
        )

        rows = _log(database_with_schema)

        assert response.status == 200
        assert rows[0].kind == "action"
        assert rows[0].path == "/about#pdf"
        assert rows[0].visitor == rows[1].visitor

    @pytest.mark.parametrize(
        "payload",
        [
            {"target": "pdf"},
            {"target": "pdf", "page": "/admin"},
            {"target": "rm -rf", "page": "/about"},
        ],
    )
    async def test_an_unknown_action_or_page_is_refused(
        self, client, database_with_schema, payload
    ):
        response = await client.post("/contact", json=payload)

        assert response.status == 400
        assert _log(database_with_schema) == []

    async def test_actions_are_not_offered_as_pages(self, client, database_with_schema):
        await client.get("/about", headers={"User-Agent": IPHONE})
        await client.post("/contact", json={"target": "share", "page": "/about"})

        assert VisitsRepository(database_with_schema).paths() == ["/about"]

    def test_an_action_is_not_a_step_of_the_route(self):
        action = Visit(
            at=datetime(2026, 11, 3, 10, 1), kind="action", path="/about#pdf",
            visitor="a", identity=None,
        )
        session = _sessions([_visit(0), action, _visit(2, path="/project")])[0]

        assert session.actions == ["pdf"]
        assert session.contacts == []

    async def test_the_session_shows_its_actions(
        self, client, login, create_user, users
    ):
        await client.get("/project", headers={"User-Agent": IPHONE})
        await client.post(
            "/contact",
            json={"target": "trace-notes", "page": "/project"},
            headers={"User-Agent": IPHONE},
        )
        users.set_admin(users.get_by_username(TEST_USERNAME).id, True)
        await login(client)
        with_passkey(client, users)

        body = await (await client.get("/admin/sessions")).text()

        assert '<span class="badge">trace-notes</span>' in body


class TestSourceFilter:
    async def test_the_tag_keeps_the_rest_of_that_visitors_route(
        self, client, database_with_schema
    ):
        await client.get("/about?from=hh", headers={"User-Agent": IPHONE})
        await client.get("/project", headers={"User-Agent": IPHONE})
        await client.get("/about", headers={"User-Agent": WINDOWS_CHROME})
        repo = VisitsRepository(database_with_schema)

        found = repo.recent(campaign="hh")

        assert [v.path for v in found] == ["/project", "/about"]
        assert repo.count(campaign="hh") == 2
        assert repo.campaigns() == ["hh"]

    async def test_the_log_page_filters_by_source(
        self, client, login, create_user, users
    ):
        await client.get("/about?from=hh", headers={"User-Agent": IPHONE})
        await client.get("/project", headers={"User-Agent": IPHONE})
        await client.get("/demo", headers={"User-Agent": WINDOWS_CHROME})
        users.set_admin(users.get_by_username(TEST_USERNAME).id, True)
        await login(client)
        with_passkey(client, users)

        body = await (await client.get("/admin/visits?from=hh")).text()

        assert '<option value="hh" selected>hh</option>' in body
        assert '<td class="name">/project</td>' in body
        assert '<td class="name">/demo</td>' not in body

    async def test_an_unknown_source_shows_everything(
        self, client, login, create_user, users
    ):
        await client.get("/demo", headers={"User-Agent": WINDOWS_CHROME})
        users.set_admin(users.get_by_username(TEST_USERNAME).id, True)
        await login(client)
        with_passkey(client, users)

        body = await (await client.get("/admin/visits?from=nope")).text()

        assert '<td class="name">/demo</td>' in body


@pytest.mark.parametrize("header", ["Sec-Purpose", "Purpose"])
async def test_prefetch_only_counts_when_opened(client, database_with_schema, header):
    response = await client.get("/project", headers={header: "prefetch"})
    body = await response.text()
    assert "data-prefetched" in body
    assert 'data-next="/about"' in body
    assert response.headers["Cache-Control"] == "private, no-store"
    assert not _log(database_with_schema)

    opened = await client.post("/contact", json={"target": "view", "page": "/project"})
    assert opened.status == 200
    row, = _log(database_with_schema)
    assert (row.kind, row.path) == ("view", "/project")


async def test_view_reports_only_accept_public_documents(client):
    for page in ("/admin", "/demo", "/about?from=test", "/en/about"):
        result = await client.post("/contact", json={"target": "view", "page": page})
        assert result.status == 400


async def test_ordinary_document_counts_without_a_beacon(client, database_with_schema):
    body = await (await client.get("/about")).text()
    assert 'data-next="/project"' in body
    assert "data-prefetched" not in body
    assert len(_log(database_with_schema)) == 1


async def test_busy_view_queue_keeps_contacts_and_drains_on_shutdown(
    manager, database_with_schema, web_server_factory, monkeypatch, caplog
):
    monkeypatch.setattr("app.web.server.VIEW_QUEUE_SIZE", 1)
    server = web_server_factory(manager, database_with_schema)
    record = server._visits.record
    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    release = threading.Event()

    def delayed(kind, **details):
        if kind == "view":
            loop.call_soon_threadsafe(started.set)
            if not release.wait(5):
                raise TimeoutError
        return record(kind, **details)

    monkeypatch.setattr(server._visits, "record", delayed)
    async with TestClient(TestServer(server.build_app())) as browser:
        try:
            async with asyncio.timeout(3):
                assert (await browser.get("/about")).status == 200
                await started.wait()
                opened = await browser.post(
                    "/contact", json={"target": "view", "page": "/project"}
                )
                assert opened.status == 200
                assert (await browser.get("/about")).status == 200
                assert "View queue full" in caplog.text
                click = await browser.post("/contact", json={"target": "telegram"})
                assert click.status == 200
                assert [v.kind for v in _log(database_with_schema)] == ["contact"]
        finally:
            release.set()

    assert [v.path for v in _log(database_with_schema)] == [
        "telegram", "/project", "/about"
    ]


async def test_failed_view_does_not_notify_or_stop_worker(
    manager, database_with_schema, web_server_factory, monkeypatch, caplog
):
    server = web_server_factory(manager, database_with_schema)
    record = server._visits.record
    notifications = []

    def fail_about(kind, **details):
        if details["path"] == "/about":
            return False
        return record(kind, **details)

    monkeypatch.setattr(server._visits, "record", fail_about)
    monkeypatch.setattr(server, "_visit_recorded", lambda: notifications.append(1))
    async with TestClient(TestServer(server.build_app())) as browser:
        assert (await browser.get("/about")).status == 200
        assert (await browser.get("/project")).status == 200

    assert "View write failed" in caplog.text
    assert [v.path for v in _log(database_with_schema)] == ["/project"]
    assert len(notifications) == 1

import json
import re

import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.web.pages import nav


@pytest.fixture
def web_server(expenses_manager, database_with_schema, web_server_factory):
    return web_server_factory(expenses_manager, database_with_schema)


@pytest.fixture
async def client(web_server, create_user, login):
    test_server = TestServer(web_server.build_app())
    async with TestClient(test_server) as test_client:
        await login(test_client)
        yield test_client


@pytest.fixture
async def guest(web_server):
    test_server = TestServer(web_server.build_app())
    async with TestClient(test_server) as test_client:
        yield test_client


def _view(body: str) -> dict:
    """The description the page embedded for the browser to paint."""
    match = re.search(
        r'<script type="application/json" id="initial-view">(.*?)</script>',
        body,
        re.S,
    )
    assert match, "page did not embed its description"
    return json.loads(match.group(1))


class TestPageRoute:
    async def test_page_is_served_to_a_signed_in_browser(self, client):
        response = await client.get("/expenses")

        assert response.status == 200
        assert "text/html" in response.headers["Content-Type"]
        body = await response.text()
        assert "@import" not in body
        assert "__FONT_FACES__" not in body
        assert "url('/fonts/manrope-normal-latin.woff2')" in body

    async def test_page_embeds_its_description(self, client):
        body = await (await client.get("/expenses")).text()

        view = _view(body)

        assert view["title"] == "Расходы"
        assert "totals" in view
        assert "forms" in view

    async def test_page_is_protected_from_a_guest(self, guest):
        """No session means no page. The auth middleware answers before the
        handler runs, so the browser gets the login form rather than the
        analytics."""
        response = await guest.get("/expenses", allow_redirects=False)

        assert response.status == 303
        assert response.headers["Location"] == "/login"

    async def test_api_call_without_a_session_is_401(self, guest):
        response = await guest.post(
            "/api/page/action",
            json={"page": "/expenses", "action": "month", "payload": {}},
        )

        assert response.status == 401

    async def test_a_path_no_plugin_claimed_is_404(self, client):
        """Nothing routes an unclaimed path, so there is nothing to leak."""
        response = await client.get("/not-a-page")

        assert response.status == 404

    async def test_every_page_is_in_the_menu(self, client):
        """Otherwise a plugin exists a visitor cannot find."""
        for path in ("/", "/expenses", "/applications", "/about", "/project"):
            body = await (await client.get(path)).text()

            assert 'href="/expenses"' in body, path
            assert 'href="/applications"' in body, path

    async def test_the_menu_is_one_render_not_a_fetch(self, client):
        """Server-rendered, so it is there with scripting turned off."""
        body = await (await client.get("/")).text()

        assert "api/pages" not in body
        assert "<details class=\"menu\"" in body

    async def test_the_current_page_is_marked(self, client):
        body = await (await client.get("/expenses")).text()

        assert '<a href="/expenses" aria-current="page">Расходы</a>' in body

    async def test_the_page_embeds_its_path_not_the_plugin_name(
        self, client
    ):
        """The action endpoint resolves the owning plugin by path.

        Embedding the plugin name here instead made every button on the page
        answer "Unknown page", which is exactly what it did: the page looked
        fine and nothing on it worked.
        """
        body = await (await client.get("/expenses")).text()

        assert "'/expenses'" in body
        assert "'expenses'" not in body

    async def test_sections_are_drawn_only_when_the_description_has_them(
        self, client
    ):
        """A plugin that sends no month, chart or funnel must still render.

        The applications page sent none of them, and the renderer read
        `view.month.label` before drawing anything — so one missing key threw
        and the page came up blank. This asserts the guard that prevents it:
        sections go through one list, each behind a presence check.
        """
        body = await (await client.get("/applications")).text()

        assert "SECTIONS" in body
        assert "if (view[key] != null)" in body

    async def test_a_page_without_a_month_hides_the_month_control(
        self, client
    ):
        """The arrows are spending's; applications has no month to move."""
        body = await (await client.get("/applications")).text()

        assert 'id="monthpick" hidden' in body
        assert "hasMonth" in body

    async def test_a_live_page_refreshes_itself_only_when_idle(self, client):
        body = await (await client.get("/applications")).text()

        assert "if (liveStopped || document.hidden) return false;" in body
        assert "liveBusy || actions > 0 || readerIsBusy()" in body
        assert "generation !== started" in body
        assert "new EventSource('/api/events')" in body
        assert "change.origin !== TAB" in body
        assert "'visibilitychange'" in body
        assert "const LIVE_EVERY_MS = 10000;" in body
        assert "response.status === 401" in body
        assert "JSON.stringify(data.view) !== JSON.stringify(view)" in body
        assert _view(body).get("live") is None

    async def test_hidden_survives_a_display_rule(self, client):
        """`hidden` loses to any author `display`.

        `.monthpick` sets `display: flex`, which is exactly what happened: the
        attribute was set, the script believed the element was gone, and the
        arrows stayed on screen on a page with no month. A browser cannot be
        asked about this from a test, so the guard is asserted instead.
        """
        body = await (await client.get("/applications")).text()

        assert "[hidden] { display: none !important; }" in body

    async def test_a_rendered_link_is_re_checked_and_not_a_referrer(
        self, client
    ):
        """An href is followed by the browser, so it is checked again here.

        The plugin refuses a non-http scheme on the way in; this is the second
        refusal, because a value in a column is not the same thing as a value
        a browser will navigate to. `noopener` keeps the page that opens from
        reaching back through window.opener.
        """
        body = await (await client.get("/applications")).text()

        assert "noopener noreferrer" in body
        assert "test(value)" in body


class TestPageAction:
    async def _act(self, client, action, payload):
        return await client.post(
            "/api/page/action",
            json={"page": "/expenses", "action": action, "payload": payload},
        )

    async def test_unknown_page_is_404(self, client):
        response = await client.post(
            "/api/page/action",
            json={"page": "/nothing", "action": "month", "payload": {}},
        )

        assert response.status == 404

    async def test_unknown_action_is_400(self, client):
        response = await self._act(client, "explode", {})

        assert response.status == 400

    async def test_month_changes_the_report(self, client):
        response = await self._act(client, "month", {"month": "2026-05"})

        view = (await response.json())["view"]

        assert view["month"]["value"] == "2026-05"
        assert view["month"]["label"] == "май 2026"

    async def test_adding_a_category_is_reflected_on_the_page(self, client):
        await self._act(client, "catadd", {"name": "Еда"})

        response = await self._act(client, "month", {"month": "2026-05"})
        options = (await response.json())["view"]["forms"][0]["fields"][0]["options"]

        assert [option["label"] for option in options] == ["Еда"]

    async def test_spending_shows_up_in_the_returned_view(self, client):
        await self._act(client, "catadd", {"name": "Еда"})

        response = await self._act(client, "month", {"month": "2026-05"})
        form = (await response.json())["view"]["forms"][0]
        category_id = form["fields"][0]["options"][0]["value"]
        today = form["fields"][2]["value"]

        response = await self._act(
            client,
            "spend",
            {
                "category_id": category_id,
                "amount": "320",
                "spent_at": today,
                "month": "2026-05",
                "screen": "analytics",
            },
        )

        assert response.status == 200
        view = (await response.json())["view"]
        assert view["title"] == "Расходы"
        assert view["list"][0]["rows"][0]["amount"] == "320"

    async def test_a_plugin_error_comes_back_as_400(self, client):
        response = await self._act(client, "catadd", {"name": ""})

        assert response.status == 400
        assert "error" in (await response.json())

    async def test_rejects_a_payload_that_is_not_an_object(self, client):
        response = await client.post(
            "/api/page/action",
            json={"page": "/expenses", "action": "month", "payload": "nope"},
        )

        assert response.status == 400

    async def test_a_malformed_month_is_a_400_not_a_500(self, client):
        """The browser is not trusted and the page caused this one.

        It used to answer "Internal Error" for a month it had mangled itself,
        which points a reader at the server when the fault was on the page.
        """
        response = await self._act(client, "month", {"month": "24320-09"})

        assert response.status == 400
        assert "месяц" in (await response.json())["error"]

    async def test_the_view_carries_its_neighbouring_months(self, client):
        body = await (await client.get("/expenses")).text()

        view = _view(body)

        assert view["month"]["prev"] and view["month"]["next"]
        # The page does not recompute these; if it did, the server would have
        # no reason to send them.
        assert view["month"]["prev"] < view["month"]["value"]

    async def test_the_month_control_is_the_two_arrows_only(self, client):
        """A select brings its own up/down arrows.

        With arrows either side of it the control offered two different ways
        to change the month and neither listed every month holding data, so
        the navigation is the two buttons and the label between them.
        """
        body = await (await client.get("/expenses")).text()

        assert '<select id="month"' not in body
        assert 'id="month"' in body and "readonly" in body
        assert "prev-month" in body and "next-month" in body


class TestApplicationsPage:
    async def test_the_page_is_served(self, client):
        response = await client.get("/applications")

        assert response.status == 200

        view = _view(await response.text())

        assert view["title"] == "Отклики"
        assert view["funnel"]["kind"] == "funnel"

    async def test_it_is_protected_from_a_guest(self, guest):
        response = await guest.get("/applications", allow_redirects=False)

        assert response.status == 303
        assert response.headers["Location"] == "/login"

    async def test_an_application_can_be_added_and_moved(self, client):
        added = await client.post(
            "/api/page/action",
            json={
                "page": "/applications",
                "action": "add",
                "payload": {"company": "Ромашка", "role": "BI-аналитик"},
            },
        )
        assert added.status == 200

        view = (await added.json())["view"]
        row = view["table"]["rows"][0]

        assert row["company"] == "Ромашка"
        assert row["status"] == "applied"

        moved = await client.post(
            "/api/page/action",
            json={
                "page": "/applications",
                "action": "stage",
                "payload": {"id": str(row["id"]), "status": "answered"},
            },
        )

        assert moved.status == 200
        assert (await moved.json())["view"]["table"]["rows"][0]["status"] == (
            "answered"
        )

    async def test_an_illegal_stage_is_refused_over_the_wire(self, client):
        """The machine is enforced server-side, not only by which buttons are
        drawn — a stale page must not be able to skip a stage."""
        added = await client.post(
            "/api/page/action",
            json={
                "page": "/applications",
                "action": "add",
                "payload": {"company": "Ромашка", "role": "BI"},
            },
        )
        row = (await added.json())["view"]["table"]["rows"][0]

        response = await client.post(
            "/api/page/action",
            json={
                "page": "/applications",
                "action": "stage",
                "payload": {"id": str(row["id"]), "status": "offer"},
            },
        )

        assert response.status == 400


class TestIsolation:
    """Two accounts on the same page must not see each other's spending."""

    async def test_one_accounts_categories_are_absent_from_the_other(
        self, web_server, create_user, login
    ):
        create_user("first-user")
        create_user("second-user")

        server = TestServer(web_server.build_app())

        async with TestClient(server) as first, TestClient(server) as second:
            await login(first, username="first-user")
            await login(second, username="second-user")

            async def act(client, action, payload):
                response = await client.post(
                    "/api/page/action",
                    json={"page": "/expenses", "action": action, "payload": payload},
                )
                return await response.json()

            await act(first, "catadd", {"name": "Еда"})
            await act(second, "catadd", {"name": "Дом"})

            first_view = (await act(first, "month", {"month": "2026-05"}))["view"]
            second_view = (await act(second, "month", {"month": "2026-05"}))["view"]

        first_options = first_view["forms"][0]["fields"][0]["options"]
        second_options = second_view["forms"][0]["fields"][0]["options"]

        assert [o["label"] for o in first_options] == ["Еда"]
        assert [o["label"] for o in second_options] == ["Дом"]

    async def test_one_accounts_spending_is_absent_from_the_other(
        self, web_server, create_user, login
    ):
        create_user("first-user")
        create_user("second-user")

        server = TestServer(web_server.build_app())

        async with TestClient(server) as first, TestClient(server) as second:
            await login(first, username="first-user")
            await login(second, username="second-user")

            async def act(client, action, payload):
                response = await client.post(
                    "/api/page/action",
                    json={"page": "/expenses", "action": action, "payload": payload},
                )
                return await response.json()

            await act(first, "catadd", {"name": "Еда"})
            form = (await act(first, "month", {"month": "2026-05"}))["view"][
                "forms"
            ][0]

            # The date the page offers is today, so the month under test is
            # read back from it rather than hardcoded — a report for a month
            # that has nothing in it correctly shows zero.
            spent_at = form["fields"][2]["value"]
            month = spent_at[:7]

            await act(
                first,
                "spend",
                {
                    "category_id": form["fields"][0]["options"][0]["value"],
                    "amount": "500",
                    "spent_at": spent_at,
                },
            )

            first_view = (await act(first, "month", {"month": month}))["view"]
            second_view = (
                await act(second, "month", {"month": month, "screen": "analytics"})
            )["view"]

        assert first_view["totals"]["items"][0]["value"] == "500"
        assert second_view["totals"]["items"][0]["value"] == "0"
        assert second_view["chart"]["items"] == []


def _group(body: str) -> str:
    match = re.search(r'<details class="plugins"[^>]*>.*?</details>', body, re.S)
    assert match, "no plugins group"
    return match.group(0)


class TestPluginsGroup:
    async def test_plugin_pages_sit_in_one_group_in_order(self, client):
        body = await (await client.get("/")).text()
        menu = body[body.index('<nav class="menuitems">') :]

        group = _group(menu)
        assert "<summary>Плагины</summary>" in group
        assert 'href="/expenses"' in group
        assert 'href="/applications"' in group
        before, after = menu.split(group, 1)
        assert 'href="/demo"' in before
        assert 'href="/about"' in after
        assert 'href="/expenses"' not in before + after

    async def test_it_opens_on_a_plugin_page(self, client):
        group = _group(await (await client.get("/expenses")).text())

        assert group.startswith('<details class="plugins" open>')
        assert '<a href="/expenses" aria-current="page">' in group

    async def test_it_stays_closed_elsewhere(self, client):
        group = _group(await (await client.get("/about")).text())

        assert group.startswith('<details class="plugins">')
        assert "aria-current" not in group

    async def test_a_guest_gets_demo_links(self, guest):
        group = _group(await (await guest.get("/about")).text())

        assert group.startswith('<details class="plugins">')
        assert 'href="/demo/expenses"' in group
        assert 'href="/expenses"' not in group

    def test_a_guest_on_a_demo_plugin_page_gets_it_open(self):
        pages = [{"page": "/expenses", "title": "Расходы"}]
        group = _group(nav("/demo/expenses", pages, guest=True))

        assert group.startswith('<details class="plugins" open>')
        assert '<a href="/demo/expenses" aria-current="page">' in group

    def test_no_plugin_pages_means_no_group(self):
        assert 'class="plugins"' not in nav("/", [], guest=False)

    async def test_the_outer_menu_script_targets_the_outer_menu(self, client):
        body = await (await client.get("/expenses")).text()

        assert body.index('<details class="menu">') < body.index('class="plugins"')
        assert "document.querySelector('.menu')" in body

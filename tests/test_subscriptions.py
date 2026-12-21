from datetime import date, datetime
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.core.identity import WEB, Identity, guest
from app.core.results import CommandError
from app.plugins import subscriptions
from app.plugins.subscriptions import SubscriptionsPlugin, schedule

BASE = dict(
    name="Music",
    amount="199,99",
    currency="RUB",
    period="month",
    payment="manual",
    due="2028-01-31",
)
OTHER = Identity(kind=WEB, id="other")


@pytest.fixture
def plugin(database_with_schema, monkeypatch):
    monkeypatch.setattr(subscriptions, "local_now", lambda: datetime(2028, 1, 31, 9))
    return SubscriptionsPlugin(AsyncMock(), database_with_schema)


def items(view):
    return view["subscriptions"]["items"]


@pytest.mark.parametrize(
    ("period", "start", "today", "due"),
    [
        ("week", "2028-01-31", "2028-02-10", "2028-02-14"),
        ("month", "2028-01-31", "2028-02-01", "2028-02-29"),
        ("month", "2028-01-31", "2028-03-01", "2028-03-31"),
        ("quarter", "2028-01-31", "2028-03-01", "2028-04-30"),
        ("year", "2028-02-29", "2031-03-01", "2032-02-29"),
    ],
)
def test_rollover(period, start, today, due):
    first = date.fromisoformat(start)
    entry = dict(
        period=period, due=first, anchor_day=first.day, status="active", payment="auto"
    )
    assert schedule(entry, date.fromisoformat(today))[0].isoformat() == due


@pytest.mark.parametrize(
    "bad",
    [
        {"name": " "},
        {"amount": "0"},
        {"amount": "1.234"},
        {"amount": "NaN"},
        {"url": "javascript:alert(1)"},
        {"period": "day"},
        {"due": "2027-02-29"},
        {"payment": []},
        {"currency": "XXX"},
    ],
)
async def test_invalid(plugin, web_identity, bad):
    with pytest.raises(CommandError):
        await plugin.page_action(web_identity, "add", BASE | bad)


async def test_manual_payment(plugin, web_identity, monkeypatch):
    category = plugin.expenses.add_category(web_identity, "Music")
    (item,) = items(
        await plugin.page_action(
            web_identity, "add", BASE | {"category_id": str(category)}
        )
    )
    assert not plugin.expenses.count(web_identity)
    (updated,) = items(await plugin.page_action(web_identity, "pay", item))
    assert updated["due"] == "2028-02-29"
    with pytest.raises(CommandError):
        await plugin.page_action(web_identity, "pay", item)
    (expense,) = plugin.expenses.recent(web_identity)
    assert expense["amount"] == Decimal("199.99")
    monkeypatch.setattr(subscriptions, "local_now", lambda: datetime(2028, 3, 1))
    (late,) = items(await plugin.page_view(web_identity))
    assert late["due"] == "2028-02-29"
    (paid,) = items(await plugin.page_action(web_identity, "pay", late))
    assert paid["due"] == "2028-03-31"


async def test_auto_foreign_payment(plugin, web_identity):
    category = plugin.expenses.add_category(web_identity, "Cloud")
    (item,) = items(
        await plugin.page_action(
            web_identity,
            "add",
            BASE
            | dict(
                payment="auto",
                due="2027-12-15",
                currency="USD",
                category_id=str(category),
            ),
        )
    )
    assert item["due"] == "2028-02-15"
    assert not plugin.expenses.count(web_identity)
    with pytest.raises(CommandError):
        await plugin.page_action(web_identity, "pay", item)
    (updated,) = items(
        await plugin.page_action(web_identity, "pay", item | {"rubles": "1 290,51"})
    )
    assert updated["payable"] == ""
    (expense,) = plugin.expenses.recent(web_identity)
    assert expense["amount"] == Decimal("1290.51")
    assert expense["spent_at"] == date(2028, 1, 15)


async def test_owner_and_status(plugin, web_identity):
    category = plugin.expenses.add_category(OTHER, "Private")
    with pytest.raises(CommandError):
        await plugin.page_action(
            web_identity, "add", BASE | {"category_id": str(category)}
        )
    (item,) = items(await plugin.page_action(web_identity, "add", BASE))
    assert not items(await plugin.page_view(OTHER))
    for action in ("edit", "pay", "delete", "status"):
        with pytest.raises(CommandError):
            await plugin.page_action(OTHER, action, item | {"status": "paused"})
    (item,) = items(
        await plugin.page_action(web_identity, "edit", item | {"name": "Updated"})
    )
    assert item["name"] == "Updated"
    for status in ("paused", "archived", "active"):
        (item,) = items(
            await plugin.page_action(
                web_identity, "status", item | {"status": status, "tab": status}
            )
        )
    assert not items(await plugin.page_action(web_identity, "delete", item))


async def test_remind_once(plugin, web_identity, monkeypatch):
    tomorrow = BASE | {"due": "2028-02-01"}
    await plugin.page_action(guest("test"), "add", tomorrow)
    (item,) = items(await plugin.page_action(web_identity, "add", tomorrow))
    await plugin.page_action(web_identity, "status", item | {"status": "paused"})
    await plugin.page_action(
        web_identity, "add", tomorrow | {"payment": "auto", "due": "2027-11-01"}
    )
    monkeypatch.setattr(subscriptions, "local_now", lambda: datetime(2028, 1, 31, 8))
    await plugin.process_due()
    plugin._notifier.deliver.assert_not_awaited()
    monkeypatch.setattr(subscriptions, "local_now", lambda: datetime(2028, 1, 31, 9))
    await plugin.process_due()
    await plugin.process_due()
    plugin._notifier.deliver.assert_awaited_once()
    assert plugin._notifier.deliver.await_args.args[0] == web_identity
    assert "Music" in plugin._notifier.deliver.await_args.args[1]


async def test_demo(plugin, pages_manager, database_with_schema, web_server_factory):
    pages_manager.register(plugin)
    server = web_server_factory(pages_manager, database_with_schema)
    async with TestClient(TestServer(server.build_app())) as client:
        response = await client.get("/demo/subscriptions")
        assert response.status == 200
        body = await response.text()
        assert "Домашний интернет" in body
        assert "drawSubscriptions" in body

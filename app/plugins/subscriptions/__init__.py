import asyncio
import calendar
import logging
import re
from contextlib import suppress
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from app.core.config import Config
from app.core.identity import Identity, is_guest
from app.core.results import CommandError, reply
from app.db.expenses_repo import ExpensesRepository
from app.db.subscriptions_repo import SubscriptionsRepository

from ..base import BasePlugin
from ..expenses import GUEST_EXPENSE_LIMIT

logger = logging.getLogger(__name__)
PERIODS = {
    "week": "Еженедельно",
    "month": "Ежемесячно",
    "quarter": "Ежеквартально",
    "year": "Ежегодно",
}
CURRENCIES = {"RUB": "₽", "USD": "$", "EUR": "€"}
PAYMENTS = {"auto": "Автоплатёж", "manual": "Ручная оплата"}
TABS = {"active": "Активные", "paused": "Приостановленные", "archived": "Архив"}
MONTHS = {"month": 1, "quarter": 3, "year": 12}


def local_now():
    return datetime.now(ZoneInfo(Config.DISPLAY_TIMEZONE))


def occurrence(entry, steps):
    due = entry["due"]
    if entry["period"] == "week":
        return due + timedelta(weeks=steps)
    months = MONTHS[entry["period"]]
    year, month = divmod(due.year * 12 + due.month - 1 + months * steps, 12)
    month += 1
    return date(
        year, month, min(entry["anchor_day"], calendar.monthrange(year, month)[1])
    )


def schedule(entry, today):
    due = entry["due"]
    if entry["payment"] == "manual" or due >= today or entry["status"] != "active":
        return due, due if due <= today else None
    if entry["period"] == "week":
        steps = (today - due).days // 7
    else:
        months = (today.year - due.year) * 12 + today.month - due.month
        steps = months // MONTHS[entry["period"]]
    if occurrence(entry, steps) < today:
        steps += 1
    upcoming = occurrence(entry, steps)
    return upcoming, upcoming if upcoming == today else occurrence(entry, steps - 1)


def amount(value):
    value = value.replace(" ", "").replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", value) or Decimal(value) <= 0:
        raise CommandError("Укажите положительную сумму с точностью до копеек.")
    return Decimal(value)


def money(entry):
    return (
        f"{entry['amount']:,.2f}".replace(",", " ")
        .replace(".", ",")
        .removesuffix(",00")
        + " "
        + CURRENCIES[entry["currency"]]
    )


def fields(payload, categories, entry, today):
    name = payload.get("name", "").strip()
    if not 1 <= len(name) <= 100:
        raise CommandError("Укажите название до 100 символов.")
    period, payment, currency = (
        payload.get(k) for k in ("period", "payment", "currency")
    )
    if period not in PERIODS or payment not in PAYMENTS or currency not in CURRENCIES:
        raise CommandError("Проверьте период, тип оплаты и валюту.")
    url = payload.get("url", "").strip()
    if url:
        try:
            parsed = urlsplit(url)
            if (
                parsed.scheme not in ("https", "http")
                or not parsed.hostname
                or len(url) > 2048
                or "\\" in url
                or any(c.isspace() for c in url)
            ):
                raise ValueError
        except ValueError:
            raise CommandError("Укажите ссылку с https:// или http://.") from None
    category = payload.get("category_id", "")
    if category and category not in categories:
        raise CommandError("Выберите действующую категорию.")
    try:
        due = date.fromisoformat(payload.get("due", ""))
        if not 1 <= due.year <= 9998:
            raise ValueError
    except ValueError:
        raise CommandError("Проверьте дату списания.") from None
    anchor = due.day
    if (
        entry
        and period == entry["period"]
        and payment == entry["payment"]
        and due == schedule(entry, today)[0]
    ):
        due, anchor = entry["due"], entry["anchor_day"]
    return (
        name,
        amount(payload.get("amount", "")),
        currency,
        period,
        payment,
        due,
        anchor,
        int(category) if category else None,
        url,
    )


class SubscriptionsPlugin(BasePlugin):
    name = "subscriptions"
    page = "/subscriptions"
    page_title = "Подписки"
    description = "Подписки и регулярные платежи"
    tables = {"subscriptions": "Подписки"}
    demo = True
    web_only = True
    page_script = str(Path(__file__).with_name("page.js"))

    def __init__(self, notifier, database, persons=None):
        self.repo = SubscriptionsRepository(database)
        self.expenses = ExpensesRepository(database)
        self._persons = persons
        self._notifier = notifier
        self._worker_task = None

    async def execute(self, command, args, identity):
        return reply("Подписки — на веб-странице.")

    async def page_view(self, identity):
        return await self.page_action(identity, "view", {})

    async def page_action(self, identity, action, payload):
        if not isinstance(payload, dict) or any(
            not isinstance(v, str) or "\0" in v for v in payload.values()
        ):
            raise CommandError("Проверьте поля формы.")
        today = local_now().date()
        readable = self._readable_as(identity)
        entries = self.repo.entries(readable)
        categories = {
            str(c["id"]): c["name"] for c in self.expenses.categories(identity)
        }
        tab = payload.get("tab", "active")
        if tab not in TABS:
            raise CommandError("Неизвестная вкладка.")
        if action == "add":
            if is_guest(identity) and len(entries) >= 25:
                raise CommandError("В демо доступно до 25 подписок.")
            self.repo.add(identity, fields(payload, categories, None, today))
            tab = "active"
        elif action != "view":
            entry = next(
                (
                    e
                    for e in entries
                    if str(e["id"]) == payload.get("id")
                    and str(e["revision"]) == payload.get("revision")
                ),
                None,
            )
            if not entry:
                raise CommandError("Запись изменилась или удалена. Обновите страницу.")
            if action == "edit":
                self.repo.change(
                    entry, action, fields(payload, categories, entry, today)
                )
            elif action == "status" and payload.get("status") in TABS:
                self.repo.change(entry, action, (payload["status"],))
            elif action == "delete":
                self.repo.change(entry, action)
            elif action == "pay" and entry["status"] == "active":
                self._pay(identity, entry, payload, today)
            else:
                raise CommandError("Действие недоступно.")
        if action != "view":
            entries = self.repo.entries(readable)
        items = []
        for entry in entries:
            if entry["status"] != tab:
                continue
            due, payable = schedule(entry, today)
            items.append(
                {
                    "id": str(entry["id"]),
                    "revision": str(entry["revision"]),
                    "name": entry["name"],
                    "amount": str(entry["amount"]),
                    "price": money(entry),
                    "period": entry["period"],
                    "currency": entry["currency"],
                    "payment": entry["payment"],
                    "due": due.isoformat(),
                    "payable": payable.isoformat() if payable else "",
                    "category_id": str(entry["category_id"] or ""),
                    "url": entry["url"],
                }
            )
        return {
            "title": self.page_title,
            "keep": {"tab": tab},
            "subscriptions": {
                "today": today.isoformat(),
                "items": sorted(items, key=lambda x: x["due"]),
                "tabs": TABS,
                "categories": categories,
                "periods": PERIODS,
                "payments": PAYMENTS,
                "currencies": CURRENCIES,
            },
        }

    def _pay(self, identity, entry, payload, today):
        _, payable = schedule(entry, today)
        if not payable or payload.get("payable") != payable.isoformat():
            raise CommandError("Проверьте дату платежа.")
        expense = None
        if entry["category_id"]:
            if (
                is_guest(identity)
                and self.expenses.count(identity) >= GUEST_EXPENSE_LIMIT
            ):
                raise CommandError("Достигнут лимит расходов в демо.")
            rubles = (
                entry["amount"]
                if entry["currency"] == "RUB"
                else amount(payload.get("rubles", ""))
            )
            expense = (rubles, payable if entry["payment"] == "auto" else today)
        next_due = occurrence({**entry, "due": payable}, 1)
        self.repo.change(entry, "pay", (next_due,), expense)

    async def seed_demo(self, identity):
        today = local_now().date()
        for name, cost, currency, payment, delay in [
            ("Домашний интернет", 850, "RUB", "manual", 0),
            ("Облачное хранилище", 5, "USD", "auto", 2),
            ("Музыка", 299, "RUB", "auto", 7),
        ]:
            due = today + timedelta(days=delay)
            self.repo.add(
                identity,
                (name, cost, currency, "month", payment, due, due.day, None, ""),
            )

    async def on_startup(self):
        self._worker_task = asyncio.create_task(self._worker())

    async def on_shutdown(self):
        if self._worker_task:
            self._worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._worker_task
            self._worker_task = None

    async def _worker(self):
        while True:
            try:
                await self.process_due()
            except Exception:
                logger.exception("Subscription reminder check failed")
            await asyncio.sleep(300)

    async def process_due(self):
        now = local_now()
        if now.hour < 9:
            return
        tomorrow = now.date() + timedelta(days=1)
        for entry in self.repo.upcoming(tomorrow):
            if schedule(entry, now.date())[0] != tomorrow or not self.repo.claim(
                entry, tomorrow
            ):
                continue
            try:
                await self._notifier.deliver(
                    Identity.parse(entry["user_id"]),
                    f"Завтра, {tomorrow:%d.%m}, {PAYMENTS[entry['payment']].lower()}: "
                    f"{entry['name']} — {money(entry)}",
                    url=self.page,
                )
            except Exception:
                logger.exception("Subscription reminder failed for %s", entry["id"])

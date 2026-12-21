from psycopg.rows import dict_row

from app.core.identity import ids_of
from app.core.results import CommandError
from app.db.database import Database


class SubscriptionsRepository:
    def __init__(self, database: Database):
        self.database = database

    def entries(self, readable):
        with self.database.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT * FROM subscriptions WHERE user_id = ANY(%s) ORDER BY due, id",
                (ids_of(readable),),
            )
            return cur.fetchall()

    def add(self, identity, fields):
        with self.database.connect() as conn:
            conn.execute(
                """
                INSERT INTO subscriptions
                    (user_id, name, amount, currency, period, payment,
                     due, anchor_day, category_id, url)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (str(identity), *fields),
            )

    def change(self, entry, action, fields=(), expense=None):
        query = {
            "edit": """UPDATE subscriptions SET
                (name, amount, currency, period, payment,
                     due, anchor_day, category_id, url)
                = (%s,%s,%s,%s,%s,%s,%s,%s,%s), revision = revision + 1""",
            "status": "UPDATE subscriptions SET status = %s, revision = revision + 1",
            "pay": "UPDATE subscriptions SET due = %s, revision = revision + 1",
            "delete": "DELETE FROM subscriptions",
        }[action]
        with self.database.connect() as conn:
            changed = conn.execute(
                query + " WHERE id = %s AND user_id = %s AND revision = %s",
                (*fields, entry["id"], entry["user_id"], entry["revision"]),
            )
            if not changed.rowcount:
                raise CommandError("Запись изменилась. Обновите страницу.")
            if expense:
                amount, paid_on = expense
                inserted = conn.execute(
                    """
                    INSERT INTO expenses (user_id, category_id, amount, spent_at, note)
                    SELECT user_id, id, %s, %s, %s FROM expense_categories
                    WHERE id = %s AND user_id = %s AND NOT is_archived
                    """,
                    (
                        amount,
                        paid_on,
                        entry["name"],
                        entry["category_id"],
                        entry["user_id"],
                    ),
                )
                if not inserted.rowcount:
                    raise CommandError("Выберите действующую категорию расходов.")

    def upcoming(self, tomorrow):
        with self.database.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT * FROM subscriptions
                WHERE status = 'active' AND user_id NOT LIKE 'web:guest:%%'
                  AND (due = %s OR (payment = 'auto' AND due < %s))
                  AND notified_for IS DISTINCT FROM %s
                """,
                (tomorrow, tomorrow, tomorrow),
            )
            return cur.fetchall()

    def claim(self, entry, tomorrow):
        with self.database.connect() as conn:
            return conn.execute(
                """
                UPDATE subscriptions SET notified_for = %s
                WHERE id = %s AND revision = %s AND status = 'active'
                  AND notified_for IS DISTINCT FROM %s
                """,
                (tomorrow, entry["id"], entry["revision"], tomorrow),
            ).rowcount

CREATE TABLE subscriptions (
    id BIGSERIAL PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    amount NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL CHECK (currency IN ('RUB','USD','EUR')),
    period TEXT NOT NULL CHECK (period IN ('week','month','quarter','year')),
    payment TEXT NOT NULL CHECK (payment IN ('auto','manual')),
    due DATE NOT NULL,
    anchor_day INTEGER NOT NULL CHECK (anchor_day BETWEEN 1 AND 31),
    category_id BIGINT REFERENCES expense_categories(id) ON DELETE SET NULL,
    url TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','archived')),
    notified_for DATE,
    revision INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX subscriptions_owner ON subscriptions (user_id);
CREATE INDEX subscriptions_due ON subscriptions (due) WHERE status = 'active';

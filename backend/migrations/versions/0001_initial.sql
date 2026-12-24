-- Начальная схема PostgreSQL 18. Изменения после применения оформлять новой ревизией.
-- Все четыре значения упорядочены как энергия, белки, жиры, углеводы.
CREATE TABLE accounts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email_key text NOT NULL UNIQUE CHECK (btrim(email_key) <> ''),
    password_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE diaries (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id bigint UNIQUE REFERENCES accounts(id),
    guest_expires_at timestamptz,
    CHECK ((account_id IS NULL) = (guest_expires_at IS NOT NULL))
);
CREATE INDEX diaries_expiry ON diaries (guest_expires_at) WHERE account_id IS NULL;

CREATE TABLE sessions (
    token_digest bytea PRIMARY KEY,
    diary_id bigint NOT NULL REFERENCES diaries(id) ON DELETE CASCADE,
    pending_guest_id bigint UNIQUE REFERENCES diaries(id) ON DELETE SET NULL,
    decision text CHECK (decision IN ('transfer', 'discard')),
    expires_at timestamptz NOT NULL,
    CHECK (pending_guest_id IS NULL OR (pending_guest_id <> diary_id AND decision IS NULL))
);
CREATE INDEX sessions_diary ON sessions (diary_id);
CREATE INDEX sessions_expiry ON sessions (expires_at);

CREATE TABLE products (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source text NOT NULL,
    source_key text NOT NULL,
    source_record text NOT NULL,
    release_tag text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('basic', 'dish', 'branded')),
    original_name text NOT NULL CHECK (btrim(original_name) <> ''),
    name_ru text CHECK (btrim(name_ru) <> ''),
    brand text,
    kcal numeric(10,5) NOT NULL CHECK (kcal BETWEEN 0 AND 900),
    protein numeric(10,5) NOT NULL CHECK (protein BETWEEN 0 AND 100),
    fat numeric(10,5) NOT NULL CHECK (fat BETWEEN 0 AND 100),
    carbs numeric(10,5) NOT NULL CHECK (carbs BETWEEN 0 AND 100),
    revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
    active boolean NOT NULL DEFAULT true,
    UNIQUE (source, source_key),
    CHECK (kind <> 'branded' OR nullif(btrim(brand), '') IS NOT NULL),
    CHECK (protein + fat + carbs <= 101)
);

-- Один термин на строку, включая оригинал, перевод, бренд и синонимы.
CREATE TABLE product_terms (
    product_id bigint NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    term text NOT NULL CHECK (btrim(term) <> ''),
    PRIMARY KEY (product_id, term)
);
CREATE INDEX terms_prefix ON product_terms (term text_pattern_ops);

CREATE TABLE entries (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    diary_id bigint NOT NULL REFERENCES diaries(id) ON DELETE CASCADE,
    product_id bigint NOT NULL REFERENCES products(id),
    product_revision integer NOT NULL CHECK (product_revision > 0),
    display_name text NOT NULL,
    eaten_on date NOT NULL,
    meal text NOT NULL CHECK (meal IN ('breakfast', 'lunch', 'dinner', 'snack')),
    grams numeric(9,3) NOT NULL CHECK (grams > 0 AND grams < 1000000),
    kcal numeric(10,5) NOT NULL CHECK (kcal BETWEEN 0 AND 900),
    protein numeric(10,5) NOT NULL CHECK (protein BETWEEN 0 AND 100),
    fat numeric(10,5) NOT NULL CHECK (fat BETWEEN 0 AND 100),
    carbs numeric(10,5) NOT NULL CHECK (carbs BETWEEN 0 AND 100),
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    CHECK (protein + fat + carbs <= 101)
);
CREATE INDEX entries_day ON entries (diary_id, eaten_on, id);
CREATE INDEX entries_product ON entries (product_id);

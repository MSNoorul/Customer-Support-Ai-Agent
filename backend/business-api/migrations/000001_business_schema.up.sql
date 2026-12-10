-- Business schema for the simulated food-delivery platform.
-- Money is stored in paise (INR * 100). All timestamps are UTC.
-- gen_random_uuid() is built in since PostgreSQL 13; no extension needed.

-- ---------------------------------------------------------------------------
-- Tenancy and identity
-- ---------------------------------------------------------------------------

CREATE TABLE merchants (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name        text NOT NULL,
    status      text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'SUSPENDED')),
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE customers (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name       text NOT NULL,
    email           text NOT NULL UNIQUE,
    phone           text NOT NULL,
    password_hash   text NOT NULL,
    preferred_lang  text NOT NULL DEFAULT 'en',
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE staff_users (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name       text NOT NULL,
    email           text NOT NULL UNIQUE,
    password_hash   text NOT NULL,
    role            text NOT NULL CHECK (role IN ('SUPPORT_AGENT', 'OPS_ADMIN', 'MERCHANT_STAFF')),
    merchant_id     uuid REFERENCES merchants (id),
    active          boolean NOT NULL DEFAULT true,
    created_at      timestamptz NOT NULL DEFAULT now(),
    -- Merchant staff must belong to exactly one tenant; internal staff to none.
    CONSTRAINT staff_tenant_matches_role CHECK (
        (role = 'MERCHANT_STAFF' AND merchant_id IS NOT NULL)
        OR (role <> 'MERCHANT_STAFF' AND merchant_id IS NULL)
    )
);

-- ---------------------------------------------------------------------------
-- Catalogue
-- ---------------------------------------------------------------------------

CREATE TABLE zones (
    id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name  text NOT NULL,
    city  text NOT NULL,
    UNIQUE (city, name)
);

CREATE TABLE restaurants (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id        uuid NOT NULL REFERENCES merchants (id),
    zone_id            uuid NOT NULL REFERENCES zones (id),
    name               text NOT NULL,
    cuisine            text NOT NULL,
    status             text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'BUSY', 'OFFLINE')),
    avg_prep_minutes   integer NOT NULL DEFAULT 20 CHECK (avg_prep_minutes > 0),
    rating             numeric(2, 1) CHECK (rating BETWEEN 0 AND 5),
    created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX restaurants_merchant_idx ON restaurants (merchant_id);
CREATE INDEX restaurants_zone_idx ON restaurants (zone_id);

CREATE TABLE menu_items (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    restaurant_id  uuid NOT NULL REFERENCES restaurants (id),
    name           text NOT NULL,
    category       text NOT NULL,
    price_paise    bigint NOT NULL CHECK (price_paise > 0),
    is_available   boolean NOT NULL DEFAULT true
);
CREATE INDEX menu_items_restaurant_idx ON menu_items (restaurant_id);
CREATE INDEX menu_items_name_fts_idx ON menu_items USING gin (to_tsvector('simple', name));

CREATE TABLE riders (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name   text NOT NULL,
    phone       text NOT NULL,
    zone_id     uuid NOT NULL REFERENCES zones (id),
    status      text NOT NULL DEFAULT 'OFFLINE' CHECK (status IN ('OFFLINE', 'AVAILABLE', 'ON_DELIVERY')),
    updated_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Orders and delivery
-- ---------------------------------------------------------------------------

CREATE SEQUENCE order_number_seq START 100000;

CREATE TABLE orders (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    -- Human-facing reference customers quote in chat, e.g. ORD-100234.
    order_number          text NOT NULL UNIQUE DEFAULT ('ORD-' || nextval('order_number_seq')),
    customer_id           uuid NOT NULL REFERENCES customers (id),
    restaurant_id         uuid NOT NULL REFERENCES restaurants (id),
    status                text NOT NULL CHECK (status IN (
                              'PLACED', 'ACCEPTED', 'PREPARING', 'READY_FOR_PICKUP',
                              'PICKED_UP', 'DELIVERED', 'CANCELLED', 'FAILED')),
    subtotal_paise        bigint NOT NULL CHECK (subtotal_paise >= 0),
    delivery_fee_paise    bigint NOT NULL DEFAULT 0 CHECK (delivery_fee_paise >= 0),
    total_paise           bigint NOT NULL CHECK (total_paise >= 0),
    placed_at             timestamptz NOT NULL DEFAULT now(),
    accepted_at           timestamptz,
    ready_at              timestamptz,
    picked_up_at          timestamptz,
    delivered_at          timestamptz,
    cancelled_at          timestamptz,
    cancel_reason         text,
    promised_delivery_at  timestamptz NOT NULL,
    version               bigint NOT NULL DEFAULT 0
);
CREATE INDEX orders_customer_placed_idx ON orders (customer_id, placed_at DESC);
CREATE INDEX orders_restaurant_placed_idx ON orders (restaurant_id, placed_at DESC);
CREATE INDEX orders_active_idx ON orders (status)
    WHERE status NOT IN ('DELIVERED', 'CANCELLED', 'FAILED');

CREATE TABLE order_items (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id          uuid NOT NULL REFERENCES orders (id),
    menu_item_id      uuid NOT NULL REFERENCES menu_items (id),
    item_name         text NOT NULL,              -- snapshot at order time
    quantity          integer NOT NULL CHECK (quantity > 0),
    unit_price_paise  bigint NOT NULL CHECK (unit_price_paise > 0)
);
CREATE INDEX order_items_order_idx ON order_items (order_id);

CREATE TABLE order_status_history (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id     uuid NOT NULL REFERENCES orders (id),
    from_status  text,
    to_status    text NOT NULL,
    actor_type   text NOT NULL CHECK (actor_type IN ('CUSTOMER', 'RESTAURANT', 'RIDER', 'STAFF', 'AI_AGENT', 'SYSTEM')),
    actor_id     text,
    reason       text,
    occurred_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX order_status_history_order_idx ON order_status_history (order_id, occurred_at);

CREATE TABLE deliveries (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id      uuid NOT NULL UNIQUE REFERENCES orders (id),
    rider_id      uuid REFERENCES riders (id),
    status        text NOT NULL DEFAULT 'UNASSIGNED' CHECK (status IN (
                      'UNASSIGNED', 'ASSIGNED', 'PICKED_UP', 'DELIVERED', 'FAILED')),
    assigned_at   timestamptz,
    eta           timestamptz,
    updated_at    timestamptz NOT NULL DEFAULT now(),
    version       bigint NOT NULL DEFAULT 0
);
CREATE INDEX deliveries_rider_idx ON deliveries (rider_id) WHERE rider_id IS NOT NULL;

-- ---------------------------------------------------------------------------
-- Payments and refunds
-- ---------------------------------------------------------------------------

CREATE TABLE payments (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id             uuid NOT NULL REFERENCES orders (id),
    amount_paise         bigint NOT NULL CHECK (amount_paise > 0),
    status               text NOT NULL CHECK (status IN (
                             'INITIATED', 'PENDING', 'SUCCEEDED', 'FAILED',
                             'PARTIALLY_REFUNDED', 'REFUNDED')),
    method               text NOT NULL CHECK (method IN ('UPI', 'CARD', 'NETBANKING', 'WALLET', 'COD')),
    provider             text NOT NULL DEFAULT 'simulated',
    provider_payment_id  text UNIQUE,
    failure_reason       text,
    created_at           timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now(),
    version              bigint NOT NULL DEFAULT 0
);
CREATE INDEX payments_order_idx ON payments (order_id);

-- Raw provider webhooks. The unique event ID makes duplicate deliveries a no-op.
CREATE TABLE payment_webhook_events (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    provider           text NOT NULL,
    provider_event_id  text NOT NULL,
    event_type         text NOT NULL,
    payload            jsonb NOT NULL,
    received_at        timestamptz NOT NULL DEFAULT now(),
    processed_at       timestamptz,
    UNIQUE (provider, provider_event_id)
);

CREATE TABLE refund_requests (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    refund_number        text NOT NULL UNIQUE,      -- customer-facing reference, e.g. RF-7Q2K9X
    order_id             uuid NOT NULL REFERENCES orders (id),
    payment_id           uuid NOT NULL REFERENCES payments (id),
    amount_paise         bigint NOT NULL CHECK (amount_paise > 0),
    reason_code          text NOT NULL CHECK (reason_code IN (
                             'ORDER_CANCELLED', 'ORDER_FAILED', 'MISSING_ITEM', 'WRONG_ITEM',
                             'QUALITY_ISSUE', 'LATE_DELIVERY', 'PAYMENT_DEBITED_ORDER_FAILED', 'OTHER')),
    status               text NOT NULL CHECK (status IN (
                             'REQUESTED', 'PENDING_APPROVAL', 'APPROVED', 'PROCESSING',
                             'COMPLETED', 'FAILED', 'REJECTED')),
    requested_by_type    text NOT NULL CHECK (requested_by_type IN ('CUSTOMER', 'AI_AGENT', 'STAFF', 'SYSTEM')),
    requested_by_id      text NOT NULL,
    on_behalf_of         uuid REFERENCES customers (id),
    decided_by           uuid REFERENCES staff_users (id),
    decided_at           timestamptz,
    decision_note        text,
    provider_refund_id   text UNIQUE,
    failure_reason       text,
    created_at           timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now(),
    version              bigint NOT NULL DEFAULT 0
);
CREATE INDEX refund_requests_order_idx ON refund_requests (order_id);
CREATE INDEX refund_requests_pending_idx ON refund_requests (created_at) WHERE status = 'PENDING_APPROVAL';
-- At most one in-flight or completed refund per order. A new one is allowed only
-- after the previous one was REJECTED or FAILED.
CREATE UNIQUE INDEX refund_requests_one_active_per_order
    ON refund_requests (order_id)
    WHERE status NOT IN ('REJECTED', 'FAILED');

-- ---------------------------------------------------------------------------
-- Support
-- ---------------------------------------------------------------------------

CREATE SEQUENCE ticket_number_seq START 5000;

CREATE TABLE support_tickets (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_number       text NOT NULL UNIQUE DEFAULT ('TKT-' || nextval('ticket_number_seq')),
    customer_id         uuid NOT NULL REFERENCES customers (id),
    order_id            uuid REFERENCES orders (id),
    category            text NOT NULL CHECK (category IN (
                            'DELIVERY_DELAY', 'PAYMENT', 'REFUND', 'FOOD_QUALITY', 'MISSING_ITEM',
                            'WRONG_ITEM', 'CANCELLATION', 'ACCOUNT', 'HUMAN_HANDOFF', 'OTHER')),
    priority            text NOT NULL DEFAULT 'P3' CHECK (priority IN ('P1', 'P2', 'P3', 'P4')),
    queue               text NOT NULL DEFAULT 'GENERAL' CHECK (queue IN ('GENERAL', 'PAYMENTS', 'DELIVERY', 'ESCALATIONS')),
    status              text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'IN_PROGRESS', 'WAITING_CUSTOMER', 'RESOLVED', 'CLOSED')),
    subject             text NOT NULL,
    summary             text NOT NULL,
    source              text NOT NULL CHECK (source IN ('AI_AGENT', 'STAFF', 'CUSTOMER', 'SYSTEM')),
    conversation_ref    uuid,                       -- aisupport.conversations.id (no cross-DB FK)
    assigned_to         uuid REFERENCES staff_users (id),
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    resolved_at         timestamptz,
    version             bigint NOT NULL DEFAULT 0
);
CREATE INDEX support_tickets_queue_status_idx ON support_tickets (queue, status, priority);
CREATE INDEX support_tickets_customer_idx ON support_tickets (customer_id, created_at DESC);

CREATE TABLE complaints (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id        uuid NOT NULL REFERENCES orders (id),
    restaurant_id   uuid NOT NULL REFERENCES restaurants (id),
    ticket_id       uuid REFERENCES support_tickets (id),
    complaint_type  text NOT NULL CHECK (complaint_type IN (
                        'COLD_FOOD', 'MISSING_ITEM', 'WRONG_ITEM', 'QUALITY', 'HYGIENE', 'PACKAGING', 'OTHER')),
    details         text NOT NULL,
    items           jsonb NOT NULL DEFAULT '[]',     -- [{orderItemId, quantity}]
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX complaints_restaurant_idx ON complaints (restaurant_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- Cross-cutting: idempotency, outbox, audit
-- ---------------------------------------------------------------------------

CREATE TABLE idempotency_keys (
    idempotency_key  text NOT NULL,
    actor_id         text NOT NULL,                 -- the authenticated subject; keys are scoped per caller
    endpoint         text NOT NULL,                 -- e.g. 'POST /orders/{ref}/refund-requests'
    request_hash     text NOT NULL,                 -- SHA-256 of the canonical request body
    status           text NOT NULL CHECK (status IN ('IN_PROGRESS', 'COMPLETED')),
    response_status  integer,
    response_body    jsonb,
    created_at       timestamptz NOT NULL DEFAULT now(),
    expires_at       timestamptz NOT NULL DEFAULT (now() + interval '24 hours'),
    PRIMARY KEY (actor_id, idempotency_key)
);
CREATE INDEX idempotency_keys_expiry_idx ON idempotency_keys (expires_at);

CREATE TABLE outbox_events (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    aggregate_type  text NOT NULL,                  -- ORDER, PAYMENT, REFUND, DELIVERY, TICKET
    aggregate_id    uuid NOT NULL,
    event_type      text NOT NULL,                  -- e.g. REFUND_APPROVED
    topic           text NOT NULL,                  -- e.g. refund.events
    payload         jsonb NOT NULL,
    headers         jsonb NOT NULL DEFAULT '{}',    -- traceparent etc.
    created_at      timestamptz NOT NULL DEFAULT now(),
    published_at    timestamptz
);
CREATE INDEX outbox_events_unpublished_idx ON outbox_events (id) WHERE published_at IS NULL;

CREATE TABLE audit_log (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_type     text NOT NULL CHECK (actor_type IN ('CUSTOMER', 'STAFF', 'AI_AGENT', 'SYSTEM')),
    actor_id       text NOT NULL,
    on_behalf_of   text,                            -- customer/staff the AI agent acted for
    action         text NOT NULL,                   -- e.g. REFUND_REQUESTED, ORDER_READ_DENIED
    resource_type  text NOT NULL,
    resource_id    text,
    outcome        text NOT NULL CHECK (outcome IN ('SUCCESS', 'DENIED', 'FAILED')),
    agent_run_id   uuid,
    trace_id       text,
    details        jsonb NOT NULL DEFAULT '{}',
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_resource_idx ON audit_log (resource_type, resource_id, created_at DESC);
CREATE INDEX audit_log_agent_run_idx ON audit_log (agent_run_id) WHERE agent_run_id IS NOT NULL;

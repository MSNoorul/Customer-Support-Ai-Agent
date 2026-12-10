-- Read-only analytics surface for the Ask AI / operations agent.
-- The analytics_ro role (created in infrastructure/database/init) can read these
-- views and nothing else: no base tables, no customer contact details.

CREATE SCHEMA IF NOT EXISTS analytics;

CREATE VIEW analytics.v_menu_prices AS
SELECT r.id            AS restaurant_id,
       r.name          AS restaurant_name,
       r.cuisine,
       z.city,
       z.name          AS zone_name,
       m.name          AS item_name,
       m.category,
       m.price_paise,
       m.is_available
FROM menu_items m
JOIN restaurants r ON r.id = m.restaurant_id
JOIN zones z       ON z.id = r.zone_id;

CREATE VIEW analytics.v_orders AS
SELECT o.id            AS order_id,
       o.order_number,
       o.restaurant_id,
       r.name          AS restaurant_name,
       r.merchant_id,
       z.city,
       z.name          AS zone_name,
       o.status,
       o.total_paise,
       o.placed_at,
       o.delivered_at,
       o.cancelled_at,
       o.cancel_reason,
       o.promised_delivery_at,
       (o.delivered_at > o.promised_delivery_at) AS delivered_late
FROM orders o
JOIN restaurants r ON r.id = o.restaurant_id
JOIN zones z       ON z.id = r.zone_id;

CREATE VIEW analytics.v_refunds AS
SELECT rr.id            AS refund_id,
       rr.order_id,
       o.restaurant_id,
       rr.amount_paise,
       rr.reason_code,
       rr.status,
       rr.requested_by_type,
       rr.created_at,
       rr.decided_at
FROM refund_requests rr
JOIN orders o ON o.id = rr.order_id;

CREATE VIEW analytics.v_rider_performance AS
SELECT d.rider_id,
       z.name                                              AS zone_name,
       count(*)                                            AS assigned_orders,
       count(*) FILTER (WHERE d.status = 'DELIVERED')      AS delivered_orders,
       count(*) FILTER (WHERE d.status = 'FAILED')         AS failed_orders
FROM deliveries d
JOIN riders ri ON ri.id = d.rider_id
JOIN zones z   ON z.id = ri.zone_id
WHERE d.rider_id IS NOT NULL
GROUP BY d.rider_id, z.name;

GRANT USAGE ON SCHEMA analytics TO analytics_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO analytics_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA analytics GRANT SELECT ON TABLES TO analytics_ro;

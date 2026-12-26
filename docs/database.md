# Database

MySQL 8, InnoDB, `utf8mb4`. The models in `models/` are the source of truth.
`database/schema.sql` is generated from them with `flask export-schema`.

## ER diagram

```mermaid
erDiagram
    users ||--o| stores : owns
    users ||--o| cart : has
    users ||--o{ wishlist : saves
    users ||--o{ orders : places
    users ||--o{ notifications : receives
    users ||--o{ product_reviews : writes
    users |o--o{ store_approvals : reviews
    stores ||--o{ store_approvals : "has history"
    stores ||--o{ products : lists
    stores ||--o{ orders : fulfils
    categories ||--o{ products : groups
    products ||--o{ product_batches : "is stocked as"
    products ||--o{ wishlist : "is saved in"
    products ||--o{ product_reviews : "is rated by"
    products ||--o{ order_items : "is sold as"
    product_batches ||--o{ cart_items : "is added as"
    product_batches ||--o{ order_items : "supplies"
    cart ||--o{ cart_items : contains
    orders ||--|{ order_items : contains

    users {
        int id PK
        varchar email UK
        varchar password_hash
        varchar role "customer, store_owner, admin"
        varchar status "active, suspended"
    }
    stores {
        int id PK
        int owner_id FK, UK
        varchar name
        varchar approval_status
        decimal latitude
        decimal longitude
        decimal delivery_fee
    }
    categories {
        int id PK
        varchar name UK
        bool is_active
    }
    products {
        int id PK
        int store_id FK
        int category_id FK
        decimal original_price
        int min_sale_days
        varchar storage_type
        varchar moderation_status
    }
    product_batches {
        int id PK
        int product_id FK
        varchar batch_number
        int quantity_available
        decimal original_price
        varchar date_type "best_before, use_by"
        date expiry_date
        date sell_until
    }
    cart {
        int id PK
        int user_id FK, UK
    }
    cart_items {
        int id PK
        int cart_id FK
        int batch_id FK
        int quantity
    }
    wishlist {
        int id PK
        int user_id FK
        int product_id FK
    }
    orders {
        int id PK
        varchar order_number UK
        varchar checkout_token
        int customer_id FK
        int store_id FK
        varchar status
        decimal total
        date order_date
    }
    order_items {
        int id PK
        int order_id FK
        int product_id FK
        int batch_id FK
        int quantity
        decimal original_unit_price
        int discount_percent
        decimal unit_price
    }
    notifications {
        int id PK
        int user_id FK
        varchar kind
        varchar dedupe_key
        bool is_read
    }
    store_approvals {
        int id PK
        int store_id FK
        int reviewer_id FK
        varchar decision
    }
    product_reviews {
        int id PK
        int product_id FK
        int user_id FK
        int rating
    }
```

The diagram shows the main columns. See `schema.sql` for all of them.

## Rules the database enforces

| Rule | How |
| --- | --- |
| One account per email, one store per owner, one cart per customer | Unique keys |
| Batch numbers are unique within a product | Unique (`product_id`, `batch_number`) |
| Stock never goes below zero | Check on `quantity_available` |
| One submitted checkout form makes at most one order per store | Unique (`checkout_token`, `store_id`) |
| Only the five policy discounts can be stored on an order | Check on `discount_percent` |
| One review per customer per product | Unique (`user_id`, `product_id`) |
| An alert is raised once per batch and stage | Unique (`user_id`, `dedupe_key`) |
| Roles, statuses, date types and storage types are valid | Check constraints |

## Deletes

- Deleting a product removes its batches, cart lines, wishlist entries and reviews.
- Anything that has been ordered cannot be deleted. The app hides such products instead.
- A category with products cannot be deleted. Admins hide it.

## Notes

- `sell_until` is `expiry_date - max(1, min_sale_days)`. It is stored so the catalogue can
  filter on an index, and is refreshed whenever a batch or its product is saved.
- `order_items` copies the name, price, discount, date and pack weight at purchase, so later
  edits never change an order.
- Discounts are not stored on batches. They depend on today's date, so they are calculated.
- Timestamps are UTC. Dates are in the business timezone.
- `flask init-db` creates missing tables. It does not alter existing ones, so if you change a
  model on a live database, write an `ALTER TABLE` or adopt Flask-Migrate.

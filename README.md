# SaveBite

**Smart food rescue and near-expiry discount marketplace**
*Save Food. Save Money. Make Every Bite Count.*

SaveBite connects grocery stores, supermarkets and bakeries with customers who want to buy
food that is close to its date, at a discount set by one fixed, published policy.

![SaveBite homepage](docs/screenshots/home.png)

## The problem

Shops throw away edible food because it was not sold before its date. Customers would often
buy it at the right price, but don't know it is there. SaveBite aims to:

- list near-expiry food batch by batch, with its date shown clearly
- price it automatically and consistently, so stores have nothing to work out
- never sell expired food
- show stores and administrators what was sold in time and what was not

## Discount policy

| Days left | Discount | ₹100 item costs |
| --- | --- | --- |
| More than 7 | 0% | ₹100 |
| 5–7 | 10% | ₹90 |
| 3–4 | 20% | ₹80 |
| 2 | 50% | ₹50 |
| 1 | 70% | ₹30 |
| 0 or past its date | Not sellable | – |

Days left = date on the pack minus today's date in `BUSINESS_TIMEZONE`. Food dated tomorrow
has 1 day left. Food dated today has 0 and can't be sold. The policy lives in
[services/discount.py](services/discount.py) and nowhere else.

**Food safety comes before discounts:**

- "Best before" (quality) and "use by" (safety) dates are recorded and labelled separately.
- Use-by food with 1 day left is pickup only, because a delivery could arrive too late.
- A store can stop selling a product earlier, for example with fewer than 3 days left.
- An order containing food that has reached its date can't be handed over, only cancelled.
- Administrators can block any listing.

## Features

**Customers:** search and filters, stores sorted by distance, choice of batch, saved cart,
wishlist, pickup or delivery, order tracking, cancellation, reviews and notifications.

**Stores:** product and batch management, image upload, live price preview, expiry and
low-stock alerts, order processing, sales analytics.

**Administrators:** store approval, account suspension, product moderation, categories, order
monitoring, food-waste analytics.

| Product and its batches | Checkout |
| --- | --- |
| ![Product page](docs/screenshots/product.png) | ![Checkout](docs/screenshots/checkout.png) |
| **Store dashboard** | **Admin analytics** |
| ![Store dashboard](docs/screenshots/store.png) | ![Admin analytics](docs/screenshots/analytics.png) |

## Technology

Built with five languages: **Python, HTML, CSS, JavaScript and SQL**. There are no front-end
frameworks.

| Language | Where it is used |
| --- | --- |
| Python | All server code: pages, logins, discounts, stock, orders and tests |
| HTML | The pages, in `templates/` |
| CSS | All styling, written by hand in `static/css/` |
| JavaScript | Cart updates, pop-up messages and live price preview, in `static/js/` |
| SQL | The MySQL database, in `database/schema.sql` and `database/seed.sql` |

The rest are Python libraries:

| Library | What it does |
| --- | --- |
| Flask | Connects web addresses to Python functions |
| Jinja2 | Puts Python values into HTML pages |
| Flask-SQLAlchemy, PyMySQL | Read and write MySQL from Python |
| Flask-Login, Flask-WTF | Logins, and safe forms |
| Pillow | Checks and resizes uploaded photos |
| Pytest | Runs the tests |

## Quick start: no passwords

On Windows with Python 3.12 and MySQL 8 installed, double-click **`start.bat`**. It installs
what it needs, loads a demo shop and opens the site. The login page has one-click demo
accounts for a customer, a store and an administrator.

It runs its own private MySQL, with data in the `instance` folder, and leaves any other MySQL
alone. Your orders and accounts are kept between runs. The demo stock is refreshed each day
so that it never all expires. To start again from nothing, stop SaveBite and delete the
`instance` folder.

This mode is for one computer only: the database has no password, and anyone at the computer
can open the demo admin. To give other people a link, see
[Put SaveBite online](docs/hosting.md).

## Full setup on Windows

You need Python 3.12 and MySQL 8. Run these in PowerShell from the project folder.

**1. Install the packages**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell refuses to activate, run
`Set-ExecutionPolicy -Scope Process RemoteSigned` first.
On macOS or Linux, use `source .venv/bin/activate`.

**2. Create a MySQL user.** In MySQL Workbench or `mysql -u root -p`, with your own password:

```sql
CREATE DATABASE savebite CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'savebite'@'localhost' IDENTIFIED BY 'choose-a-password';
GRANT ALL PRIVILEGES ON savebite.* TO 'savebite'@'localhost';
```

**3. Configure.** Skip the copy if you already have a `.env` file.

```powershell
copy .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Put the printed value in `.env` as `SECRET_KEY`, and your MySQL password as `DB_PASSWORD`.

**4. Create the tables and an administrator**

```powershell
flask init-db
flask create-admin
flask seed-demo
```

`create-admin` asks for an email and password, unless they are set in `.env`. `seed-demo` is
optional. It loads invented stores and orders and prints the demo logins.

**5. Run**

```powershell
flask run
```

Open <http://127.0.0.1:5000>.

You can also load the SQL files directly, using `database/schema.sql` and then
`database/seed.sql`. Demo accounts loaded this way can't log in, because no password is stored
in the repository.

### Commands

| Command | What it does |
| --- | --- |
| `flask init-db` | Creates missing tables. `--reset` deletes all data first |
| `flask create-admin` | Creates an administrator |
| `flask seed-demo` | Loads demo data |
| `flask check-expiry` | Creates expiry alerts for every store |
| `flask export-schema` | Regenerates `database/schema.sql` from the models |

## Expiry alerts need a schedule

Prices and expiry blocking are worked out from today's date on every request, so they are
always current and need no background job. **Alerts are different.** They are created when a
store opens its dashboard, or when `flask check-expiry` runs. Nothing runs it for you.

To run it daily on Windows, just after midnight, with your own path:

```powershell
schtasks /Create /SC DAILY /ST 00:05 /TN "SaveBite expiry" /TR "cmd /c cd /d C:\path\to\SaveBite && .venv\Scripts\flask.exe check-expiry"
```

With cron: `5 0 * * * cd /path/to/SaveBite && .venv/bin/flask check-expiry`

Running it more than once is safe. Each batch raises one alert per stage.

## Tests

```powershell
pytest
```

This uses SQLite in memory, so it needs no setup. The test for simultaneous checkouts needs
MySQL row locks and is skipped on SQLite. To run everything on MySQL, create an empty database
whose name ends in `_test` and set `TEST_DATABASE_URL` (see `.env.example`).
**The tests delete everything in that database.**

## How it fits together

```mermaid
flowchart LR
    Browser -->|HTML forms, fetch| Routes
    Routes -->|validate| Forms
    Routes --> Services
    Services -->|SQLAlchemy| MySQL[(MySQL)]
    Routes -->|Jinja2| Browser
```

- **Routes** check who you are and what you may do, then call a service.
- **Services** hold every business rule: discounts, stock, checkout, order steps, analytics.
- **Models** define tables and constraints.

**Checkout** is a single database transaction. It locks the cart and then the batches,
recalculates dates, prices, eligibility and stock, and creates one order per store. If the
total differs from what the customer saw, nothing is ordered and they review the new total.
Submitting the same form twice returns the first order.

**Security:** hashed passwords, CSRF tokens, role checks on every private route, ownership
checks on every record, a strict content security policy, limited login attempts, and uploads
that are decoded and re-encoded instead of stored as sent.

### Project structure

```text
app.py            Application factory, template filters, error pages
cli.py            Setup and maintenance commands
start.py          Runs everything on this computer (start.bat)
wsgi.py           Entry point for hosting
deploy.py         Uploads to a host (deploy.bat), which then runs setup_host.py
config.py         Settings, read from .env
extensions.py     Database, login and CSRF objects
forms.py          Form fields and validation
models/           Database tables
routes/           Pages: auth, main, products, cart, orders, customer, store, admin
services/         Business rules: discount, expiry, inventory, cart, ordering, analytics...
templates/        Jinja2 pages, with shared pieces in partials/
static/           CSS, JavaScript, fonts, illustrations, uploads
database/         schema.sql and seed.sql
docs/             Database documentation and screenshots
tests/            Pytest suite
```

### Database

There are 13 tables. The ER diagram and constraints are in
[docs/database.md](docs/database.md).

## How "food rescued" is estimated

For completed orders, SaveBite adds up pack weight × quantity for items bought with 7 days or
fewer left. Stores enter the pack weights. It is an estimate, not a measurement: it assumes
the food would otherwise have been wasted and that it was eaten, and neither can be checked.
Items without a weight are left out, and no carbon or water saving is claimed.

## Limitations

- No real payments. Customers pay cash on pickup or use a simulated sandbox. Cash payments are
  marked paid when the store completes the order.
- Notifications appear in the app only. There is no email or SMS, and so no password reset or
  email verification.
- Stores deliver their own orders. There is no courier integration.
- Distance is a straight line, and only for stores that entered coordinates.
- Login limits are counted per server process.
- `flask run` and `start.bat` are for your own computer. To put the site online, see
  [docs/hosting.md](docs/hosting.md).

## Future enhancements

- Email notifications and password reset
- A payment gateway
- Barcode scanning to add batches
- Donating unsold food to charities before its date
- Database migrations with Flask-Migrate

## Upload to GitHub

Create an empty repository on GitHub, then:

```powershell
git init
git add .
git status        # check that .env is NOT listed
git commit -m "Add SaveBite marketplace"
git branch -M main
git remote add origin https://github.com/<your-username>/savebite.git
git push -u origin main
```

## Credits

Illustrations were drawn for this project. The Bricolage Grotesque and Figtree fonts are
included under the SIL Open Font License (see `static/fonts`).

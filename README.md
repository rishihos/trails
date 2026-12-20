# CrawlPay multi-publisher trial (v0.6)

CrawlPay supports multiple publisher accounts and multiple websites per publisher. A website is stored in the database with its own ownership challenge and its own hashed plugin credential. **Do not create Render environment variables for individual publisher domains.**

## Render deployment

1. Connect this repository/branch to a Render Web Service (Python 3).
2. Build command: `pip install -r requirements.txt`
3. Start command: `uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1`
4. Health check path: `/health`
5. Set `PILOT_PASSWORD` and `OWNER_PASSWORD` to different random ASCII secrets (16–128 characters). The owner account is created on an empty database; sign in at `/management` as `owner`.
6. For durable hosted data, create a managed PostgreSQL database and set `DATABASE_URL` to its **internal connection string**. The app will create its tables automatically. If `DATABASE_URL` is omitted, it uses local SQLite for disposable development only.

## Publisher onboarding

- Publisher registers at `/publisher`.
- Publisher adds each hostname in the Websites tab.
- Each site receives its own verification challenge.
- After ownership verification, the publisher creates a site-specific plugin key. The key is shown once; store it securely in the WordPress plugin.
- The same publisher can repeat these steps for additional websites. Other publishers can register independently. Domain ownership is unique across verified sites.

## Environment variables

Required:
- `PILOT_PASSWORD`
- `OWNER_PASSWORD`

Optional, connection-test only:
- `WP_TRIAL_KEY` (separate random secret, at least 24 characters)
- `WP_TRIAL_HOST` (the one hostname allowed for that temporary connection-only check)

The optional trial key/host pair is not used for publisher registration, site ownership verification, plugin keys, or normal gateway requests. For ordinary multi-publisher operation, leave both unset. **Do not set `WP_TRIAL_HOST` to every new publisher's website.**

## Important limitations

- Switching from the existing SQLite database to PostgreSQL starts with a fresh database; existing SQLite accounts, sites, credits, and ledger rows are not automatically migrated. Back up/export data before switching.
- The built-in subscription and payout flows are simulations only. No real payment collection or bank transfers are implemented.
- This is a staging/trial build, not production-ready protection against every crawler or cached/alternate content route. Test on a staging website and keep strict blocking disabled until delivery, cache behavior, and recovery are validated.
- Use HTTPS. Never commit database files, `.env` files, API keys, or passwords.


## Automated validation
The repository workflow compiles the Python modules, runs the regression tests, and packages the source ZIP on branch pushes and pull requests.

# Migrating Pixel from SQLite to Azure Cosmos DB (free tier)

Pixel stores activity data in a local SQLite file by default
(`~/.local/share/pixel/pixel.db`). It can instead persist to Azure Cosmos DB
for NoSQL, which lets the data live in the cloud on Azure's free tier
(1000 RU/s + 25 GB storage, forever free on one account per subscription).

## 1. Create the Cosmos DB account

1. In the Azure Portal, create a new **Azure Cosmos DB for NoSQL** account.
2. On the "Global Distribution" / basics step, enable **Apply Free Tier
   Discount**. Only one free-tier account is allowed per subscription.
3. Once created, open **Keys** in the account's left nav and copy:
   - **URI** → `PIXEL_COSMOS_ENDPOINT`
   - **PRIMARY KEY** → `PIXEL_COSMOS_KEY`

Pixel itself creates the database and its containers on first connect
(`create_database_if_not_exists` / `create_container_if_not_exists`), sized
to fit the free tier:

| Container        | Partition key | Notes                                   |
|-------------------|---------------|------------------------------------------|
| `sessions`         | `/day`        | one doc per daemon run                   |
| `window_events`     | `/day`        | active-window changes                    |
| `keyboard_stats`    | `/day`        | per-minute keyboard/mouse rollups        |
| `screenshots`       | `/day`        | screenshot metadata (files stay on disk) |
| `browser_visits`    | `/day`        | deduped by `(visited_at, url)`           |

All five containers share one 400 RU/s database-level throughput setting,
comfortably inside the free tier's 1000 RU/s. `/day` (a local `YYYY-MM-DD`
string) is the partition key because every read Pixel does — generating a
report — is scoped to a single calendar day, so reports become single- or
two-partition point queries instead of a full cross-partition scan.

Screenshot *files* themselves are not migrated — only their file paths and
metadata. They keep living on local disk (`screenshots_dir`); only the
database moves.

## 2. Configure Pixel to use Cosmos DB

Set the endpoint/key as environment variables (preferred, keeps secrets out
of the config file) — e.g. in `pixel.service` or your shell profile:

```bash
export PIXEL_COSMOS_ENDPOINT="https://<account>.documents.azure.com:443/"
export PIXEL_COSMOS_KEY="<primary key>"
```

Then edit `~/.config/pixel/pixel.toml` (`pixel config --edit`):

```toml
storage_backend = "cosmos"
cosmos_database_name = "pixel"  # optional, defaults to "pixel"
```

`storage_backend` also accepts `cosmos_endpoint` / `cosmos_key` directly in
the TOML file if you'd rather not use environment variables, but that
stores the account key in plaintext on disk — the env vars are recommended.

## 3. Migrate existing local data

If you already have a `pixel.db` with history you want to keep, run the
one-off migration script once Cosmos is configured:

```bash
python scripts/migrate_sqlite_to_cosmos.py \
    --db ~/.local/share/pixel/pixel.db \
    --database-name pixel
```

It reads every row out of the SQLite file and replays it into Cosmos via
the same `CosmosDatabase` writer the daemon itself uses (preserving
session boundaries and deduping browser visits the same way). The
`--endpoint`/`--key` flags default to `PIXEL_COSMOS_ENDPOINT` /
`PIXEL_COSMOS_KEY` if set.

The original `pixel.db` file is left untouched — nothing is deleted.

## 4. Switch back to SQLite

Set `storage_backend = "sqlite"` (or remove the line — it's the default)
to go back to the local file at any time; the two backends are independent
and neither is modified by using the other.

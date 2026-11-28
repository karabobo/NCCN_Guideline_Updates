# NCCN Guidelines PDF Archiver

Dockerized archiver for downloading NCCN Guidelines PDFs with your own NCCN account and keeping a local version history.

This project does not use NCCN AccessKey or Developer API. It builds an index from public NCCN guideline pages, logs in only when PDF download requires it, and stores the PDFs in a local archive. Use it only for your authorized personal or internal use under NCCN terms. Do not redistribute the archived PDFs.

## What It Saves

- `archive/index.yaml`: current guideline index discovered from NCCN pages.
- `archive/manifest.json`: archive state, source URLs, checksums, sizes, and saved paths.
- `archive/latest/NCCN_<Guideline_Name>_<Version>.pdf`: latest known PDF for each guideline.
- `archive/guidelines/<slug>/<Version>/NCCN_<Guideline_Name>_<Version>.pdf`: historical copies when content changes.

## Quick Start

```bash
cp .env.example .env
```

Edit `.env`:

```env
ARCHIVE_HOST_DIR=./archive
NCCN_USERNAME=your-email@example.com
NCCN_PASSWORD=your-password
NCCN_LIMIT=1
NCCN_DETAIL_LIMIT=1
```

`NCCN_LIMIT=1` limits downloads. `NCCN_DETAIL_LIMIT=1` limits detail pages read per category while testing. Clear both after you confirm the archive works.

## Step 1: Build the Index Only

This does not download PDFs.

```bash
docker compose run --rm nccn-archiver --index-only
```

Check `archive/index.yaml` and pick a slug for a small test, for example:

```env
NCCN_INCLUDE_SLUGS=gastric-cancer
NCCN_LIMIT=
NCCN_DETAIL_LIMIT=
```

For the fastest single-guideline test, bypass category scanning:

```env
NCCN_DETAIL_URLS=https://www.nccn.org/guidelines/nccn-guidelines/guidelines-detail?category=1&id=1434
```

## Step 2: Test One Download

This logs in and downloads the selected PDF, but does not save it.

```bash
docker compose run --rm nccn-archiver --dry-run
```

Then save it for real:

```bash
docker compose run --rm nccn-archiver
```

## Step 3: Run on a Schedule

Clear test filters when you are ready:

```env
NCCN_INCLUDE_SLUGS=
NCCN_LIMIT=
```

Start the scheduled service:

```bash
docker compose up -d nccn-archiver-cron
```

Default interval:

```env
NCCN_RUN_INTERVAL_HOURS=24
```

## Filters

Archive only selected guidelines:

```env
NCCN_INCLUDE_SLUGS=breast-cancer,colon-cancer,gastric-cancer
```

Skip selected guidelines:

```env
NCCN_EXCLUDE_SLUGS=older-adult-oncology
```

Limit categories:

```env
NCCN_CATEGORIES=1,2,3,4
```

For oncology guidelines only:

```env
NCCN_CATEGORIES=1
```

On a NAS or server, set the host-side archive folder:

```env
ARCHIVE_HOST_DIR=/volume1/Download/NCCN
```

Or list exact guideline detail pages:

```env
NCCN_DETAIL_URLS=https://www.nccn.org/guidelines/nccn-guidelines/guidelines-detail?category=1&id=1434
```

## PDF Variants

By default, only the main professional guideline PDF is archived:

```env
NCCN_PDF_VARIANTS=primary
```

Optional values:

```env
NCCN_PDF_VARIANTS=primary,evidence_blocks
NCCN_PDF_VARIANTS=all
```

Other recognized variants are `basic_framework`, `core_framework`, `enhanced_framework`, `patient`, and `harmonized`.

## Feishu Notifications

The archiver can notify a Feishu custom bot when guidelines are added, updated, or fail to download. It sends a message card only; PDFs remain in the archive.

```env
NCCN_NOTIFY_PROVIDER=feishu
NCCN_NOTIFY_ON=changes
NCCN_NOTIFY_TITLE=NCCN Guideline Updates
NCCN_NOTIFY_MAX_ITEMS=20
NCCN_FEISHU_WEBHOOK_URL=https://open.feishu.cn/open-apis/bot/v2/hook/...
NCCN_FEISHU_SECRET=
```

If the Feishu bot has signature verification enabled, set `NCCN_FEISHU_SECRET` to the bot secret. Send a test card before enabling the scheduled service:

```bash
docker compose run --rm nccn-archiver --notify-test
```

## Login Fallback

If normal username/password login is blocked by MFA, SSO, or browser checks, you can paste your own active NCCN cookie string:

```env
NCCN_COOKIE=ASP.NET_SessionId=...; other_cookie=...
```

Treat this like a password. It expires and should not be committed.

## GitHub Actions Daily Sync to Google Drive

This repo includes `.github/workflows/daily-nccn-sync.yml` to check NCCN guideline updates every day at **06:00 Beijing Time (22:00 UTC)** and upload new/updated PDFs directly to your personal Google Drive (`VeraMed_Library/00_Inbox` by default, so VeraMed automatically ingests and indexes them into `02_Guidelines/NCCN/`).

- No PDFs or `manifest.json` are ever committed back to Git: incremental state is persisted privately in Google Drive at `VeraMed_Library/.nccn_state/manifest.json`.
- Configure the following **GitHub Repository Secrets** (`Settings -> Secrets and variables -> Actions`):
  - `NCCN_USERNAME` and `NCCN_PASSWORD` (or `NCCN_COOKIE` if NCCN login requires browser verification)
  - `GDRIVE_TOKEN_JSON`: the JSON content of your authorized Google Drive OAuth token (`client_id`, `client_secret`, `refresh_token`, optional `root_id`)
  - Optional: `NCCN_FEISHU_WEBHOOK_URL` and `NCCN_FEISHU_SECRET` for Feishu update cards
- To test with one guideline first, open **Actions -> Daily NCCN Guidelines Sync to Google Drive -> Run workflow**, set `include_slugs=non-small-cell-lung-cancer` and `limit=1`.

## Operational Notes

- The script stores the raw PDF SHA-256, but update detection uses a normalized PDF content fingerprint so NCCN's per-download footer timestamp does not create duplicate versions.
- PDF filenames follow `NCCN_<Guideline_Name>_<Version>.pdf`, for example `NCCN_Gastric_Cancer_Version_3.2026.pdf`.
- Credentials stay outside the image in `.env`.
- Default concurrency and delay are intentionally low.
- `--dry-run` still downloads PDFs to verify content and compute hashes, but it does not write them.

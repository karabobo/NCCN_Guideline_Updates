from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _csv_env(name: str) -> set[str]:
    value = os.getenv(name, "")
    return {item.strip().lower() for item in value.split(",") if item.strip()}


def _csv_list_env(name: str) -> tuple[str, ...]:
    value = os.getenv(name, "")
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _int_csv_env(name: str, default: tuple[int, ...]) -> tuple[int, ...]:
    value = os.getenv(name, "")
    if not value.strip():
        return default
    numbers: list[int] = []
    for item in value.split(","):
        item = item.strip()
        if item:
            numbers.append(int(item))
    return tuple(numbers)


def _optional_int_env(name: str) -> int | None:
    value = os.getenv(name, "").strip()
    if not value:
        return None
    parsed = int(value)
    return parsed if parsed > 0 else None


def _bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name, "").strip().lower()
    if not value:
        return default
    return value in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    archive_host_dir: Path | None
    archive_dir: Path
    state_file: Path
    index_file: Path
    run_interval_hours: int
    username: str
    password: str
    cookie_header: str
    include_slugs: set[str]
    exclude_slugs: set[str]
    pdf_variants: set[str]
    categories: tuple[int, ...]
    detail_urls: tuple[str, ...]
    limit: int | None
    detail_limit: int | None
    request_delay_seconds: float
    max_concurrency: int
    min_pdf_bytes: int
    notify_provider: str
    notify_on: str
    notify_title: str
    notify_max_items: int
    feishu_webhook_url: str
    feishu_secret: str
    gdrive_token_json: str = ""
    gdrive_token_file: str = ""
    gdrive_root_folder: str = "VeraMed_Library"
    gdrive_root_id: str = ""
    gdrive_target_folder: str = "00_Inbox"
    gdrive_state_folder: str = ".nccn_state"
    gdrive_sync_state: bool = True
    skip_local_save: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        archive_dir = Path(os.getenv("NCCN_ARCHIVE_DIR", "/archive")).expanduser()
        archive_host_dir_value = os.getenv("ARCHIVE_HOST_DIR", "").strip()
        return cls(
            archive_host_dir=(
                Path(archive_host_dir_value).expanduser() if archive_host_dir_value else None
            ),
            archive_dir=archive_dir,
            state_file=Path(os.getenv("NCCN_STATE_FILE", archive_dir / "manifest.json")).expanduser(),
            index_file=Path(os.getenv("NCCN_INDEX_FILE", archive_dir / "index.yaml")).expanduser(),
            run_interval_hours=int(os.getenv("NCCN_RUN_INTERVAL_HOURS", "24")),
            username=os.getenv("NCCN_USERNAME", ""),
            password=os.getenv("NCCN_PASSWORD", ""),
            cookie_header=os.getenv("NCCN_COOKIE", ""),
            include_slugs=_csv_env("NCCN_INCLUDE_SLUGS"),
            exclude_slugs=_csv_env("NCCN_EXCLUDE_SLUGS"),
            pdf_variants=_csv_env("NCCN_PDF_VARIANTS") or {"primary"},
            categories=_int_csv_env("NCCN_CATEGORIES", (1, 2, 3, 4)),
            detail_urls=_csv_list_env("NCCN_DETAIL_URLS"),
            limit=_optional_int_env("NCCN_LIMIT"),
            detail_limit=_optional_int_env("NCCN_DETAIL_LIMIT"),
            request_delay_seconds=float(os.getenv("NCCN_REQUEST_DELAY_SECONDS", "2")),
            max_concurrency=max(1, int(os.getenv("NCCN_MAX_CONCURRENCY", "2"))),
            min_pdf_bytes=max(1, int(os.getenv("NCCN_MIN_PDF_BYTES", "1024"))),
            notify_provider=os.getenv("NCCN_NOTIFY_PROVIDER", "").strip().lower(),
            notify_on=os.getenv("NCCN_NOTIFY_ON", "changes").strip().lower(),
            notify_title=os.getenv("NCCN_NOTIFY_TITLE", "NCCN Guideline Updates"),
            notify_max_items=max(1, int(os.getenv("NCCN_NOTIFY_MAX_ITEMS", "20"))),
            feishu_webhook_url=os.getenv("NCCN_FEISHU_WEBHOOK_URL", ""),
            feishu_secret=os.getenv("NCCN_FEISHU_SECRET", ""),
            gdrive_token_json=os.getenv("GDRIVE_TOKEN_JSON", "").strip(),
            gdrive_token_file=os.getenv("GDRIVE_TOKEN_FILE", "").strip(),
            gdrive_root_folder=os.getenv("GDRIVE_ROOT_FOLDER", "VeraMed_Library").strip() or "VeraMed_Library",
            gdrive_root_id=os.getenv("GDRIVE_ROOT_ID", "").strip(),
            gdrive_target_folder=os.getenv("GDRIVE_TARGET_FOLDER", "00_Inbox").strip() or "00_Inbox",
            gdrive_state_folder=os.getenv("GDRIVE_STATE_FOLDER", ".nccn_state").strip() or ".nccn_state",
            gdrive_sync_state=_bool_env("GDRIVE_SYNC_STATE", True),
            skip_local_save=_bool_env("NCCN_SKIP_LOCAL_SAVE", False),
        )

    @property
    def has_login_config(self) -> bool:
        return bool(self.username and self.password)

    @property
    def has_feishu_notifications(self) -> bool:
        return self.notify_provider == "feishu" and bool(self.feishu_webhook_url)

    @property
    def has_gdrive(self) -> bool:
        return bool(self.gdrive_token_json or self.gdrive_token_file)

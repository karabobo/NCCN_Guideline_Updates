from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import httpx

from .config import Settings

LOGGER = logging.getLogger(__name__)
DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER_MIME = "application/vnd.google-apps.folder"
TOKEN_URI_DEFAULT = "https://oauth2.googleapis.com/token"


def _escape_q(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def load_token_payload(settings: Settings) -> dict[str, Any]:
    if settings.gdrive_token_json:
        return json.loads(settings.gdrive_token_json)
    if settings.gdrive_token_file:
        path = Path(settings.gdrive_token_file).expanduser()
        return json.loads(path.read_text(encoding="utf-8"))
    raise ValueError("Google Drive token is not configured.")


class GoogleDriveSync:
    """Lightweight async Google Drive v3 client using OAuth 2.0 refresh token and httpx."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None):
        self.settings = settings
        self._token_data = load_token_payload(settings)
        self._access_token: str = str(self._token_data.get("token") or "")
        self._folder_cache: dict[tuple[str, str], str] = {}
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(120.0, connect=20.0),
            follow_redirects=True,
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "GoogleDriveSync":
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()

    async def _refresh_access_token(self) -> str:
        token_uri = self._token_data.get("token_uri") or TOKEN_URI_DEFAULT
        payload = {
            "client_id": self._token_data["client_id"],
            "client_secret": self._token_data["client_secret"],
            "refresh_token": self._token_data["refresh_token"],
            "grant_type": "refresh_token",
        }
        resp = await self._client.post(token_uri, data=payload)
        resp.raise_for_status()
        data = resp.json()
        self._access_token = data["access_token"]
        return self._access_token

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        if not self._access_token:
            await self._refresh_access_token()
        headers = dict(kwargs.pop("headers", {}) or {})
        headers["Authorization"] = f"Bearer {self._access_token}"
        resp = await self._client.request(method, url, headers=headers, **kwargs)
        if resp.status_code == 401:
            await self._refresh_access_token()
            headers["Authorization"] = f"Bearer {self._access_token}"
            resp = await self._client.request(method, url, headers=headers, **kwargs)
        resp.raise_for_status()
        return resp

    async def _find_or_create_folder(self, name: str, parent_id: str | None = None) -> str:
        cache_key = (parent_id or "root", name)
        if cache_key in self._folder_cache:
            return self._folder_cache[cache_key]
        parent_clause = f"'{_escape_q(parent_id)}' in parents" if parent_id else "'root' in parents"
        q = (
            f"name = '{_escape_q(name)}' and mimeType = '{FOLDER_MIME}' "
            f"and {parent_clause} and trashed = false"
        )
        resp = await self._request(
            "GET",
            DRIVE_FILES_URL,
            params={"q": q, "fields": "files(id, name)", "pageSize": 5},
        )
        files = resp.json().get("files") or []
        if files:
            folder_id = files[0]["id"]
        else:
            body: dict[str, Any] = {"name": name, "mimeType": FOLDER_MIME}
            if parent_id:
                body["parents"] = [parent_id]
            created = await self._request(
                "POST",
                DRIVE_FILES_URL,
                params={"fields": "id"},
                json=body,
            )
            folder_id = created.json()["id"]
        self._folder_cache[cache_key] = folder_id
        return folder_id

    async def root_folder_id(self) -> str:
        if self.settings.gdrive_root_id:
            return self.settings.gdrive_root_id
        if self._token_data.get("root_id"):
            return str(self._token_data["root_id"])
        return await self._find_or_create_folder(self.settings.gdrive_root_folder, None)

    async def ensure_folder_path(self, relative_folder: str) -> str:
        parent = await self.root_folder_id()
        for segment in [p.strip() for p in relative_folder.replace("\\", "/").split("/") if p.strip()]:
            parent = await self._find_or_create_folder(segment, parent)
        return parent

    async def _find_file_in_folder(self, folder_id: str, filename: str) -> str:
        q = (
            f"name = '{_escape_q(filename)}' and '{_escape_q(folder_id)}' in parents "
            f"and mimeType != '{FOLDER_MIME}' and trashed = false"
        )
        resp = await self._request(
            "GET",
            DRIVE_FILES_URL,
            params={"q": q, "fields": "files(id, name)", "pageSize": 5},
        )
        files = resp.json().get("files") or []
        return files[0]["id"] if files else ""

    async def upload_bytes(
        self,
        folder_path: str,
        filename: str,
        content: bytes,
        mime_type: str = "application/pdf",
        app_properties: dict[str, str] | None = None,
    ) -> str:
        folder_id = await self.ensure_folder_path(folder_path)
        existing_id = await self._find_file_in_folder(folder_id, filename)
        metadata: dict[str, Any] = {"name": filename}
        if app_properties:
            metadata["appProperties"] = {k: str(v)[:100] for k, v in app_properties.items() if v}

        if existing_id:
            init_method = "PATCH"
            init_url = f"{DRIVE_UPLOAD_URL}/{existing_id}"
        else:
            init_method = "POST"
            init_url = DRIVE_UPLOAD_URL
            metadata["parents"] = [folder_id]

        init_resp = await self._request(
            init_method,
            init_url,
            params={"uploadType": "resumable", "fields": "id, name"},
            headers={
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": mime_type,
                "X-Upload-Content-Length": str(len(content)),
            },
            json=metadata,
        )
        upload_uri = init_resp.headers["Location"]
        put_resp = await self._client.put(
            upload_uri,
            content=content,
            headers={
                "Content-Type": mime_type,
                "Content-Length": str(len(content)),
            },
        )
        put_resp.raise_for_status()
        file_id = put_resp.json()["id"]
        LOGGER.info("Uploaded %s to Google Drive (%s -> %s)", filename, folder_path, file_id)
        return file_id

    async def load_remote_state(self, filename: str = "manifest.json") -> dict[str, Any] | None:
        folder_id = await self.ensure_folder_path(self.settings.gdrive_state_folder)
        file_id = await self._find_file_in_folder(folder_id, filename)
        if not file_id:
            return None
        resp = await self._request(
            "GET",
            f"{DRIVE_FILES_URL}/{file_id}",
            params={"alt": "media"},
        )
        data = resp.json()
        data.setdefault("schema", 1)
        data.setdefault("guidelines", {})
        return data

    async def save_remote_state(self, state: dict[str, Any], filename: str = "manifest.json") -> str:
        payload = (json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        return await self.upload_bytes(
            self.settings.gdrive_state_folder,
            filename,
            payload,
            mime_type="application/json",
        )

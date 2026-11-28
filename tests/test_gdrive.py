from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nccn_archiver.config import Settings
from nccn_archiver.gdrive import GoogleDriveSync


class FakeDriveTransport(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.seq = 0
        self.folders: dict[tuple[str, str], str] = {}
        self.files: dict[str, dict] = {}
        self.blobs: dict[str, bytes] = {}
        self.pending_uploads: dict[str, dict] = {}
        self.refresh_calls = 0

    def _new_id(self) -> str:
        self.seq += 1
        return f"gd_{self.seq}"

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            self.refresh_calls += 1
            return httpx.Response(200, json={"access_token": f"fresh_tok_{self.refresh_calls}"})

        if url.startswith("https://upload.example/"):
            session_id = url.rsplit("/", 1)[-1]
            meta = self.pending_uploads.pop(session_id)
            fid = meta.get("file_id") or self._new_id()
            self.files[fid] = {
                "id": fid,
                "name": meta["name"],
                "parents": meta.get("parents") or self.files.get(fid, {}).get("parents") or [],
            }
            self.blobs[fid] = request.content
            return httpx.Response(200, json={"id": fid, "name": meta["name"]})

        auth = request.headers.get("Authorization", "")
        if auth == "Bearer expired_token":
            return httpx.Response(401, json={"error": "expired"})

        parsed = urlsplit(url)
        qs = parse_qs(parsed.query)

        if parsed.path.startswith("/upload/drive/v3/files"):
            body = json.loads(request.content.decode("utf-8"))
            session_id = self._new_id()
            if request.method == "PATCH":
                body["file_id"] = parsed.path.rsplit("/", 1)[-1]
            self.pending_uploads[session_id] = body
            return httpx.Response(200, headers={"Location": f"https://upload.example/{session_id}"})

        if parsed.path.startswith("/drive/v3/files/") and qs.get("alt") == ["media"]:
            fid = parsed.path.rsplit("/", 1)[-1]
            return httpx.Response(200, content=self.blobs[fid])

        if parsed.path == "/drive/v3/files" and request.method == "GET":
            q = (qs.get("q") or [""])[0]
            matches = []
            for fid, entry in self.files.items():
                if f"name = '{entry['name']}'" in q:
                    if not entry.get("parents") or any(f"'{p}' in parents" in q for p in entry["parents"]):
                        matches.append({"id": fid, "name": entry["name"]})
            for (parent_id, name), fid in self.folders.items():
                if f"name = '{name}'" in q and f"'{parent_id}' in parents" in q:
                    matches.append({"id": fid, "name": name})
            return httpx.Response(200, json={"files": matches})

        if parsed.path == "/drive/v3/files" and request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            fid = self._new_id()
            parent = (body.get("parents") or ["root"])[0]
            self.folders[(parent, body["name"])] = fid
            return httpx.Response(200, json={"id": fid, "name": body["name"]})

        return httpx.Response(404)


class GoogleDriveSyncTest(unittest.TestCase):
    def test_token_refresh_upload_and_remote_state_roundtrip(self) -> None:
        transport = FakeDriveTransport()
        token_json = json.dumps({
            "token": "expired_token",
            "refresh_token": "r_tok",
            "client_id": "cid",
            "client_secret": "csec",
            "root_id": "root_veramed",
        })
        with tempfile.TemporaryDirectory() as tmp:
            archive_dir = Path(tmp)
            settings = Settings(
                archive_host_dir=None,
                archive_dir=archive_dir,
                state_file=archive_dir / "manifest.json",
                index_file=archive_dir / "index.yaml",
                run_interval_hours=24,
                username="",
                password="",
                cookie_header="",
                include_slugs=set(),
                exclude_slugs=set(),
                pdf_variants={"primary"},
                categories=(1,),
                detail_urls=(),
                limit=None,
                detail_limit=None,
                request_delay_seconds=0.0,
                max_concurrency=1,
                min_pdf_bytes=10,
                notify_provider="",
                notify_on="changes",
                notify_title="",
                notify_max_items=10,
                feishu_webhook_url="",
                feishu_secret="",
                gdrive_token_json=token_json,
                gdrive_target_folder="00_Inbox",
                gdrive_state_folder=".nccn_state",
            )

            async def exercise() -> None:
                async with httpx.AsyncClient(transport=transport) as http_client:
                    async with GoogleDriveSync(settings, client=http_client) as drive:
                        self.assertIsNone(await drive.load_remote_state())
                        fid1 = await drive.upload_bytes("00_Inbox", "NCCN_NSCLC_Version_3.2026.pdf", b"%PDF-1.7 test")
                        self.assertEqual(transport.blobs[fid1], b"%PDF-1.7 test")
                        # Re-uploading same filename updates in-place instead of duplicating
                        fid2 = await drive.upload_bytes("00_Inbox", "NCCN_NSCLC_Version_3.2026.pdf", b"%PDF-1.7 updated")
                        self.assertEqual(fid1, fid2)
                        self.assertEqual(transport.blobs[fid1], b"%PDF-1.7 updated")

                        state = {"schema": 1, "guidelines": {"nsclc": {"version": "Version 3.2026"}}}
                        await drive.save_remote_state(state)
                        loaded = await drive.load_remote_state()
                        self.assertEqual(loaded["guidelines"]["nsclc"]["version"], "Version 3.2026")

            asyncio.run(exercise())
            self.assertEqual(transport.refresh_calls, 1)


if __name__ == "__main__":
    unittest.main()

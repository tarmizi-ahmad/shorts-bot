"""Upload ke YouTube lewat refresh token OAuth (dibuat sekali, lihat README)."""
import os
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
# Subtitle (captions.insert) butuh izin tambahan ini. Refresh token lama (hanya youtube.upload) tidak bisa memakainya:
# buat ulang tokennya dengan KEDUA scope, lihat README / catatan di main.py.
CAPTION_SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]


def _creds(token_env: str = "YT_REFRESH_TOKEN", scopes=None):
    """token_env = nama secret refresh token. Channel berbeda = refresh token berbeda."""
    refresh = os.environ.get(token_env, "").strip()
    if not refresh:
        raise RuntimeError(f"Secret {token_env} kosong/belum dibuat (token channel tujuan upload).")
    # Refresh token terikat ke client yang membuatnya. Token "YT_REFRESH_TOKEN_COLOR" boleh memakai client sendiri
    # (YT_CLIENT_ID_COLOR / YT_CLIENT_SECRET_COLOR); bila tidak diisi, dipakai YT_CLIENT_ID / YT_CLIENT_SECRET.
    suffix = token_env[len("YT_REFRESH_TOKEN"):] if token_env.startswith("YT_REFRESH_TOKEN") else ""
    client_id = (os.environ.get("YT_CLIENT_ID" + suffix) or "").strip() or os.environ["YT_CLIENT_ID"].strip()
    client_secret = (os.environ.get("YT_CLIENT_SECRET" + suffix) or "").strip() or os.environ["YT_CLIENT_SECRET"].strip()
    return Credentials(
        token=None,
        refresh_token=refresh,
        client_id=client_id,
        client_secret=client_secret,
        token_uri="https://oauth2.googleapis.com/token",
        scopes=scopes or SCOPES,
    )


def _service(token_env: str = "YT_REFRESH_TOKEN"):
    return build("youtube", "v3", credentials=_creds(token_env))


def upload_caption(video_id: str, lang: str, srt_text: str, token_env: str = "YT_REFRESH_TOKEN", name: str = "") -> str:
    """Tambah satu track subtitle (SRT) ke video. Butuh scope youtube.force-ssl; biaya kuota sekitar 400 unit per track."""
    import io
    from googleapiclient.http import MediaIoBaseUpload
    svc = build("youtube", "v3", credentials=_creds(token_env, CAPTION_SCOPES))
    body = {"snippet": {"videoId": video_id, "language": lang, "name": name, "isDraft": False}}
    media = MediaIoBaseUpload(io.BytesIO(srt_text.encode("utf-8")), mimetype="application/octet-stream", resumable=False)
    return svc.captions().insert(part="snippet", body=body, media_body=media).execute()["id"]


def check_auth(token_env: str = "YT_REFRESH_TOKEN") -> None:
    """Cek token YouTube SEBELUM membuat video. Raise RefreshError bila token kedaluwarsa/dicabut."""
    from google.auth.transport.requests import Request
    _creds(token_env).refresh(Request())


def upload(path: str, meta: dict, privacy: str = "private", token_env: str = "YT_REFRESH_TOKEN", publish_at: str = None) -> str:
    """publish_at (RFC3339 UTC, mis. 2026-10-29T23:30:00Z): video diunggah private lalu tayang PUBLIK otomatis pada waktu itu."""
    body = {
        "snippet": {
            "title": (meta["title"] + (" #Shorts" if meta.get("shorts", True) else ""))[:100],
            "description": meta["description"] + ("\n\n#Shorts" if meta.get("shorts", True) else ""),
            "tags": meta.get("tags", []),
            "categoryId": str(meta.get("category", "24")),
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": bool(meta.get("made_for_kids", False)),
            # Wajib jujur: konten ini dibuat AI.
            "containsSyntheticMedia": True,
        },
    }
    if publish_at:
        body["status"]["privacyStatus"] = "private"
        body["status"]["publishAt"] = publish_at
    loc = meta.get("localizations")
    if loc:
        body["snippet"]["defaultLanguage"] = meta.get("default_language", "en")
        body["localizations"] = {k: {"title": v["title"][:100], "description": v["description"][:4900]} for k, v in loc.items()}
    try:
        return _insert(path, body, token_env, "snippet,status,localizations" if loc else "snippet,status")
    except Exception as e:  # noqa: BLE001 - terjemahan judul gagal jangan sampai menggagalkan upload
        if not loc or "uploadLimitExceeded" in str(e) or "exceeded the number of videos" in str(e):
            raise
        print(f"⚠️ Upload dengan judul/deskripsi multi-bahasa ditolak ({str(e)[:120]}). Mengulang tanpa terjemahan.")
        body.pop("localizations", None)
        body["snippet"].pop("defaultLanguage", None)
        return _insert(path, body, token_env, "snippet,status")


def _insert(path: str, body: dict, token_env: str, part: str) -> str:
    media = MediaFileUpload(path, mimetype="video/mp4", resumable=True)
    req = _service(token_env).videos().insert(part=part, body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]

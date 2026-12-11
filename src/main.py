"""Pipeline: topik -> naskah -> gambar -> narasi -> video -> upload (bisa beberapa profil per run)."""
import datetime as dt
import json
import os
import shutil
import re
import subprocess
import sys
import traceback
from zoneinfo import ZoneInfo

from . import colorfact, colorlong, colormix, colorvs, db, history, images, mascot, notify, script_gen, slime, slime_i18n, trends, tts, upload_facebook, upload_youtube, video

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "output")
REPORT_FILE = os.path.join(OUT_DIR, "report.txt")

# Topik yang sudah dipilih di run ini (supaya 2 profil tidak memilih topik sama, termasuk saat dry-run)
RUN_USED: set = set()


def load_cfg() -> dict:
    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
        return json.load(f)


def write_report(lines: list) -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def write_summary(title: str, results: list) -> None:
    """Ringkasan di halaman run GitHub Actions (mudah dibaca dari HP)."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    lines = [f"## {title}", ""]
    for r in results:
        bad = "ERROR" in r or "DIBATALKAN" in r or "BERMASALAH" in r
        lines.append(f"- {'❌' if bad else '✅'} {r}")
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        pass


def _process_one_profile(profile: dict, cfg: dict, tz, force: bool) -> str:
    merged_cfg = {**cfg, **profile}
    pid = merged_cfg.get("id", "default")

    print(f"\n{'='*60}\n🚀 MEMULAI MODE: {pid.upper()}\n{'='*60}")

    source_type = merged_cfg.get("source", "history")
    topic = None
    used_pending_trivia = False

    if pid == "history_fact":
        pending = db.get_pending_trivia()
        if pending:
            topic = pending
            used_pending_trivia = True
            merged_cfg["is_answer"] = True
            print(f"🧠 [{pid}] Menggunakan JAWABAN trivia kemarin: {topic.get('title', 'Unknown')[:60]}...")
        else:
            print(f"⚠️ [{pid}] Tidak ada trivia kemarin. Mengambil topik history acak.")
            used = set(db.used_topics(merged_cfg["country"])) | RUN_USED
            candidates = history.get_topics(tz)
            topic = next((t for t in candidates if t["id"] not in used), None)
            if not topic:
                return f"[{pid}] Tidak ada topik baru"
            print(f"[{pid}] Topik acak: {topic['title']}")

    elif pid == "history_trivia":
        used = set(db.used_topics(merged_cfg["country"])) | RUN_USED
        candidates = history.get_topics(tz) if source_type == "history" else trends.get_trends(merged_cfg["country"])
        topic = next((t for t in candidates if t["id"] not in used), None)
        if not topic:
            return f"[{pid}] Tidak ada topik baru"
        print(f"[{pid}] Topik trivia baru: {topic['title']}")

    if not topic:
        return f"[{pid}] Topik kosong"
    RUN_USED.add(topic["id"])

    is_trivia = pid == "history_trivia"
    year = topic.get("year")
    date_label = topic.get("date_label") or dt.datetime.now(tz).strftime("%b %d")

    # Trivia TIDAK boleh membocorkan jawaban: judul hanya memuat tanggal (tanpa tahun) dan tahun tidak ditampilkan.
    script_topic = topic
    if is_trivia:
        script_topic = {**topic, "date_label": date_label.split(",")[0].strip()}
    data = script_gen.generate(script_topic, merged_cfg)

    out = os.path.join(OUT_DIR, pid)
    os.makedirs(out, exist_ok=True)

    era = mascot.era_for_year(year) if year else "modern"
    cal = mascot.prepare(era, date_label, os.path.join(out, "cal"))
    print(f"[{pid}] Era Cal: {era}")

    # Blacklist provider (Cloudflare/Pollinations) SENGAJA dibawa ke profil berikutnya (modul images sama).
    # Tapi gambar sukses terakhir harus dilupakan: latar profil lain beda topik/era.
    images.LAST_GOOD_IMAGE = None

    clips = []
    for i, sc in enumerate(data["scenes"]):
        img, aud, clip = (os.path.join(out, f"s{i}.{e}") for e in ("png", "mp3", "mp4"))
        images.make_image(sc["image_prompt"], img, merged_cfg["width"], merged_cfg["height"])
        tts.make_voice(sc["narration"], merged_cfg["voice"], aud)
        video.make_clip(img, aud, clip, merged_cfg["width"], merged_cfg["height"], sc["narration"], cal,
                        None if is_trivia else year)
        clips.append(clip)
        print(f"[{pid}] Scene {i + 1}/{len(data['scenes'])} selesai")

    final = os.path.join(out, "final.mp4")
    video.concat(clips, os.path.join(out, "list.txt"), final)

    if os.environ.get("UPLOAD_YOUTUBE") == "0":
        # DRY-RUN: video tetap jadi (lihat Artifacts), tapi tidak ada upload & database tidak disentuh.
        print(f"[{pid}] 🧪 DRY-RUN: upload YouTube/Facebook dilewati. Video: {final}")
        return f"[{pid}] DRY-RUN video tersimpan: {final}"

    slot = _next_slot(merged_cfg, merged_cfg["country"])
    vid = upload_youtube.upload(final, data, merged_cfg.get("privacy", "private"), publish_at=slot[0] if slot else None)
    db.log_post(merged_cfg["country"], topic["id"], data["title"], vid)
    if slot:
        _log_sched(merged_cfg["country"], slot[0], vid)
    print(f"[{pid}] ✅ Terupload: https://youtube.com/shorts/{vid}" + (f" (tayang publik {slot[1]})" if slot else ""))

    if used_pending_trivia:
        db.clear_pending_trivia()
        print(f"🧹 [{pid}] Pending trivia di-clear (karena upload sukses).")

    if is_trivia:
        db.save_pending_trivia(topic)

    if upload_facebook.enabled():
        try:
            fb = upload_facebook.upload(final, data)
            print(f"[{pid}] Facebook Reel terkirim, video id: {fb}")
        except Exception as e:  # noqa: BLE001
            print(f"[{pid}] Facebook gagal: {e}")

    return f"[{pid}] https://youtube.com/shorts/{vid} — {data['title']} ({'tayang ' + slot[1] if slot else 'privacy: ' + merged_cfg.get('privacy', 'private')})"


COLOR_DEFAULTS = {
    "id": "color_mix", "voice": "en_US-lessac-medium", "width": 1080, "height": 1920,
    "privacy": "private", "token_env": "YT_REFRESH_TOKEN", "max_per_run": 2, "category": "27",
    "log_country": "COLOR",  # dicatat terpisah supaya tidak memakan kuota harian video sejarah
    "style": "kids",         # "kids" = cerah & beranimasi, "clean" = tampilan gelap polos
    "length": "long",        # "long" = sekitar 60 detik, animasi terus bergerak, ditutup ajakan like/subscribe/comment; "short" = versi lama
    "made_for_kids": False,  # True bila video memang ditujukan untuk anak (lihat catatan kebijakan YouTube)
}


_LAST_SLOT = None


def _last_sched(country: str):
    """Waktu tayang terjauh yang sudah terjadwal (dari run sebelumnya), dibaca dari catatan SCHED_<negara> di database."""
    try:
        vals = [dt.datetime.fromisoformat(t.replace("Z", "+00:00")) for t in db.used_topics("SCHED_" + country)]
        return max(vals) if vals else None
    except Exception as e:  # noqa: BLE001
        print(f"ℹ️ Riwayat jadwal tidak terbaca ({str(e)[:80]}). Slot dihitung tanpa riwayat.")
        return None


def _log_sched(country: str, iso: str, vid: str) -> None:
    try:
        db.log_post("SCHED_" + country, iso, "jadwal tayang", vid)
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ Jadwal tidak tercatat di database ({str(e)[:80]}). Video tetap terjadwal di YouTube.")


def _hm(t: str):
    hh, mm = re.split(r"[:.]", str(t).strip())  # toleran: "14:30" maupun "14.30"
    return int(hh), int(mm)


def _next_slot(cfg: dict, country: str):
    """Jadwal tayang YouTube. Kunci config: "schedule_times": ["06:30"], "schedule_weekend_times": ["07:30","20:30"],
    "schedule_tz": "Asia/Jakarta". Sabtu/Minggu dihitung menurut zona schedule_tz. Tanpa weekend_times, jam weekday dipakai tiap hari.
    Mengembalikan (RFC3339 UTC, teks lokal) atau None bila jadwal tidak dipakai. Slot selalu SESUDAH slot terjauh yang sudah ada,
    jadi tidak bentrok antar-run maupun antar-video."""
    global _LAST_SLOT
    weekday = cfg.get("schedule_times") or []
    weekend = cfg.get("schedule_weekend_times") or weekday
    if not weekday and not weekend:
        return None
    tz = ZoneInfo(cfg.get("schedule_tz", "Asia/Jakarta"))
    now = dt.datetime.now(tz)
    floor = now + dt.timedelta(minutes=20)  # YouTube butuh waktu tayang di masa depan
    for prev in (_LAST_SLOT, _last_sched(country)):
        if prev is not None and prev.astimezone(tz) > floor:
            floor = prev.astimezone(tz)
    pick = None
    for day in range(0, 40):
        d0 = now + dt.timedelta(days=day)
        times = weekend if d0.weekday() >= 5 else weekday
        for hh, mm in sorted(_hm(t) for t in times):
            sl = d0.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if sl > floor:
                pick = sl
                break
        if pick:
            break
    _LAST_SLOT = pick
    return pick.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), pick.strftime("%a %d %b %H:%M ") + str(tz)


def color_cfg(cfg: dict) -> dict:
    return {**COLOR_DEFAULTS, **cfg.get("color_mix", {})}


def _manual_ref(pid: str, tid: str, data: dict, final: str) -> None:
    """Dry-run color_mix: tulis judul, deskripsi, tag, dan SQL catatan agar bisa upload manual."""
    q = lambda t: "'" + str(t).replace("'", "''") + "'"
    sql = (f"insert into posts (country, topic_id, title, video_id)\n"
           f"select 'COLOR', {q(tid)}, {q(data['title'])}, null\n"
           f"where not exists (select 1 from posts where country = 'COLOR' and topic_id = {q(tid)});")
    tags = ", ".join(data.get("tags", []))
    src = f"Artikel sumber: {data['source']}\n\n" if data.get("source") else ""
    sfx = " #shorts" if data.get("shorts", True) else ""
    block = (f"## {tid}\n\nVideo: {final}\n\n{src}### Judul\n```\n{data['title']}{sfx}\n```\n\n"
             f"### Deskripsi\n```\n{data['description']}\n```\n\n### Tag\n```\n{tags}\n```\n\n"
             f"### SQL (jalankan SETELAH video diupload manual)\n```sql\n{sql}\n```\n\n")
    print("\n" + block)
    try:
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(os.path.join(OUT_DIR, "color_meta.md"), "a", encoding="utf-8") as f:
            f.write(block)
        sp = os.environ.get("GITHUB_STEP_SUMMARY")
        if sp:
            with open(sp, "a", encoding="utf-8") as f:
                f.write(block)
    except OSError as e:
        print(f"⚠️ Gagal menulis referensi manual: {e}")


def _color_length(ccfg: dict) -> str:
    """Pilihan saat run Actions (COLOR_LENGTH) menang atas config.json; default 'long' (sekitar 60 detik)."""
    v = (os.environ.get("COLOR_LENGTH") or ccfg.get("length") or "long").strip().lower()
    return "short" if v.startswith("short") else "long"


def _process_versus(item: str, ccfg: dict, suggest_used: set) -> str:
    """color_mix 'A vs B': video perbedaan dua warna."""
    pid = ccfg["id"]
    a, b = colorvs.build(item)
    tid = colorvs.topic_id(a, b)
    print(f"\n{'='*60}\n🎨 MEMULAI MODE: {pid.upper()} VERSUS -> {a['label']} vs {b['label']}\n{'='*60}")
    data = colorvs.generate(a, b)
    data["category"] = ccfg["category"]
    data["made_for_kids"] = bool(ccfg.get("made_for_kids", False))
    out = os.path.join(OUT_DIR, pid, tid.replace(":", "_").replace("#", "x"))
    os.makedirs(out, exist_ok=True)
    cal = mascot.prepare("modern", "Colors", os.path.join(out, "cal"))
    suggest = colormix.suggestions(a["label"], suggest_used)
    w, h = ccfg["width"], ccfg["height"]
    long_mode = _color_length(ccfg) == "long"
    if long_mode:
        data["scenes"] = colorlong.vs_scenes(a, b, data)
    clips = []
    for i, sc in enumerate(data["scenes"]):
        aud, clip = (os.path.join(out, f"s{i}.{e}") for e in ("mp3", "mp4"))
        fdir = os.path.join(out, f"f{i}")
        tts.make_voice(sc["narration"], ccfg["voice"], aud)
        if long_mode:
            dur = video._duration(aud)
            src = colorlong.vs_render(sc["kind"], a, b, fdir, w, h, dur + 0.3, suggest, data["_diff_lines"])
            video.make_clip(src, aud, clip, w, h, sc["narration"], cal, None, zoom=False, frames=True, fps_in=colorlong.FPS)
            shutil.rmtree(fdir, ignore_errors=True)
        else:
            src = colorvs.render(sc["kind"], a, b, fdir, w, h, suggest, diff_lines=data["_diff_lines"])
            video.make_clip(src, aud, clip, w, h, sc["narration"], cal, None, zoom=False, frames=True)
        clips.append(clip)
        print(f"[{pid}] Scene {i + 1}/{len(data['scenes'])} selesai ({sc['kind']})")
    final = os.path.join(out, "final.mp4")
    video.concat(clips, os.path.join(out, "list.txt"), final)
    print(f"[{pid}] Durasi video: {video._duration(final):.1f} detik")

    if os.environ.get("UPLOAD_YOUTUBE") == "0":
        print(f"[{pid}] 🧪 DRY-RUN: upload dilewati. Video: {final}")
        _manual_ref(pid, tid, data, final)
        return f"[{pid}] DRY-RUN video tersimpan: {final}"

    slot = _next_slot(ccfg, ccfg["log_country"])
    vid = upload_youtube.upload(final, data, ccfg["privacy"], ccfg["token_env"], publish_at=slot[0] if slot else None)
    if slot:
        _log_sched(ccfg["log_country"], slot[0], vid)
    print(f"[{pid}] ✅ Terupload: https://youtube.com/shorts/{vid}" + (f" (tayang publik {slot[1]})" if slot else ""))
    suggest_used.add(tid)
    try:
        db.log_post(ccfg["log_country"], tid, data["title"], vid)
    except Exception as e:  # noqa: BLE001
        print(f"[{pid}] ⚠️ Gagal mencatat ke database (video tetap terupload): {str(e)[:150]}")
    return f"[{pid}] https://youtube.com/shorts/{vid} — {data['title']} ({'tayang ' + slot[1] if slot else 'privacy: ' + ccfg['privacy']})"


def _process_color(item: str, ccfg: dict, suggest_used: set) -> str:
    if colorvs.is_versus(item):
        return _process_versus(item, ccfg, suggest_used)
    pid = ccfg["id"]
    label, spoken, rgb = colormix.parse_color(item)
    c = colormix.composition(label, spoken, rgb)
    tid = colormix.topic_id(label)
    print(f"\n{'='*60}\n🎨 MEMULAI MODE: {pid.upper()} -> {label} ({c['hex']})\n{'='*60}")
    print(f"[{pid}] Cat: {c['paint']} | Layar: {c['screen']}")

    style = ccfg.get("style", "kids")
    data = colormix.generate(c, style)
    data["category"] = ccfg["category"]
    data["made_for_kids"] = bool(ccfg.get("made_for_kids", False))
    out = os.path.join(OUT_DIR, pid, tid.replace(":", "_").replace("#", "x"))
    os.makedirs(out, exist_ok=True)
    cal = mascot.prepare("modern", "Colors", os.path.join(out, "cal"))
    suggest = colormix.suggestions(label, suggest_used)

    w, h = ccfg["width"], ccfg["height"]
    long_mode = style == "kids" and _color_length(ccfg) == "long"
    if long_mode:
        data["scenes"] = colorlong.scenes(c, data)
    clips = []
    for i, sc in enumerate(data["scenes"]):
        img, aud, clip = (os.path.join(out, f"s{i}.{e}") for e in ("png", "mp3", "mp4"))
        if long_mode:
            tts.make_voice(sc["narration"], ccfg["voice"], aud)
            dur = video._duration(aud)
            fdir = os.path.join(out, f"f{i}")
            src = colorlong.render(sc["kind"], c, fdir, w, h, dur + 0.3, suggest)
            video.make_clip(src, aud, clip, w, h, sc["narration"], cal, None, zoom=False, frames=True, fps_in=colorlong.FPS)
            shutil.rmtree(fdir, ignore_errors=True)  # bingkai panjang memakai banyak ruang
        else:
            if style == "kids":
                src = colormix.render_kids(sc["kind"], c, os.path.join(out, f"f{i}"), w, h, suggest)
            else:
                colormix.render_scene(sc["kind"], c, img, w, h, suggest)
                src = img
            tts.make_voice(sc["narration"], ccfg["voice"], aud)
            video.make_clip(src, aud, clip, w, h, sc["narration"], cal, None, zoom=False, frames=(style == "kids"))
        clips.append(clip)
        print(f"[{pid}] Scene {i + 1}/{len(data['scenes'])} selesai ({sc['kind']})")

    final = os.path.join(out, "final.mp4")
    video.concat(clips, os.path.join(out, "list.txt"), final)

    if os.environ.get("UPLOAD_YOUTUBE") == "0":
        print(f"[{pid}] 🧪 DRY-RUN: upload dilewati. Video: {final}")
        _manual_ref(pid, tid, data, final)
        return f"[{pid}] DRY-RUN video tersimpan: {final}"

    slot = _next_slot(ccfg, ccfg["log_country"])
    vid = upload_youtube.upload(final, data, ccfg["privacy"], ccfg["token_env"], publish_at=slot[0] if slot else None)
    if slot:
        _log_sched(ccfg["log_country"], slot[0], vid)
    print(f"[{pid}] ✅ Terupload: https://youtube.com/shorts/{vid}" + (f" (tayang publik {slot[1]})" if slot else ""))
    suggest_used.add(tid)
    try:
        db.log_post(ccfg["log_country"], tid, data["title"], vid)
    except Exception as e:  # noqa: BLE001 - video sudah terupload, jangan dianggap gagal
        print(f"[{pid}] ⚠️ Gagal mencatat ke database (video tetap terupload): {str(e)[:150]}")
    return f"[{pid}] https://youtube.com/shorts/{vid} — {data['title']} ({'tayang ' + slot[1] if slot else 'privacy: ' + ccfg['privacy']})"


def _used_color_topics(ccfg: dict) -> set:
    try:
        return set(db.used_topics(ccfg["log_country"]))
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ Riwayat tidak terbaca ({str(e)[:100]}). Lanjut tanpa riwayat.")
        return set()


def fact_cfg(cfg: dict) -> dict:
    """color_fact = video PANJANG landscape 16:9 (> 3 menit) demi jam tayang. Timpa lewat blok "color_fact" di config.json."""
    return {**color_cfg(cfg), "id": "color_fact", "width": 1920, "height": 1080, "max_per_run": 1, "facts": colorfact.LONG_FACTS,
            "min_seconds": 185, "subtitles": True, **cfg.get("color_fact", {})}


def _fact_jobs(ccfg: dict):
    """Mode color_fact: tiap tema di kolom 'colors' (dipisah ; atau baris baru) menjadi satu video panjang.
    Kolom kosong: otomatis memilih dari antrean THEMES_LONG (warna yang paling banyak dicari + topik penasaran) yang belum pernah dibuat."""
    themes = colorfact.split_themes(os.environ.get("COLORS", ""))
    limit = int(ccfg["max_per_run"])
    used = _used_color_topics(ccfg)
    if themes:
        if len(themes) > limit:
            print(f"⚠️ {len(themes)} tema, dibatasi {limit} per run. Sisanya diabaikan.")
        return [(f"color_fact:{t}", (lambda t=t: _process_fact(t, ccfg, used))) for t in themes[:limit]]
    taken, probe, peek = set(), set(), []
    for _ in range(limit):
        nxt = colorfact.pick_auto(used, probe, colorfact.THEMES_LONG, "factlong")
        if not nxt:
            break
        peek.append(nxt[0])
        probe.add(colorfact.topic_for(nxt[1], "factlong"))
    print(f"ℹ️ Kolom tema kosong, otomatis memilih dari antrean: {peek}")
    return [(f"color_fact:auto{i + 1}", (lambda: _auto_fact(ccfg, used, taken))) for i in range(len(peek))]


def _auto_fact(ccfg: dict, used: set, taken: set) -> str:
    """Ambil tema otomatis berikutnya; bila artikelnya tidak cocok atau faktanya kurang, coba tema berikutnya (maks 4 percobaan)."""
    last = None
    for _ in range(4):
        nxt = colorfact.pick_auto(used, taken, colorfact.THEMES_LONG, "factlong")
        if not nxt:
            break
        taken.add(colorfact.topic_for(nxt[1], "factlong"))
        try:
            return _process_fact(nxt[0], ccfg, used, preset=nxt)
        except (colorfact.ThemeRejected, RuntimeError) as e:
            last = e
            print(f"⚠️ Tema otomatis '{nxt[0]}' dilewati: {str(e)[:150]}")
    raise RuntimeError(f"Tidak ada tema otomatis yang berhasil dibuat. Terakhir: {str(last)[:150]}" if last else
                       "Semua tema otomatis sudah pernah dibuat. Isi tema sendiri di kolom 'colors'.")


def _process_fact(theme: str, ccfg: dict, used: set, preset=None) -> str:
    pid = "color_fact"
    print(f"\n{'='*60}\n🎨 MEMULAI MODE: COLOR_FACT (video panjang landscape) -> {theme}\n{'='*60}")
    data = colorfact.generate_long(theme, int(ccfg.get("facts", colorfact.LONG_FACTS)), preset)
    tid = data["topic_id"]
    if tid in used and os.environ.get("FORCE") != "1":
        return f"[{pid}] ⏭️ '{theme}' sudah pernah dibuat ({tid} ada di database). Dilewati. Pakai force untuk membuat ulang."
    data["category"] = ccfg["category"]
    data["made_for_kids"] = bool(ccfg.get("made_for_kids", False))
    out = os.path.join(OUT_DIR, pid, re.sub(r"[^a-z0-9]+", "_", tid.lower()))
    os.makedirs(out, exist_ok=True)
    w, h = ccfg["width"], ccfg["height"]
    subs = bool(ccfg.get("subtitles", True))  # teks dibakar ke video (bukan file .srt)
    clips, durs = [], []
    for i, sc in enumerate(data["scenes"]):
        aud, clip = (os.path.join(out, f"s{i}.{e}") for e in ("mp3", "mp4"))
        tts.make_voice(sc["narration"], ccfg["voice"], aud)
        fdir = os.path.join(out, f"f{i}")
        dur = video._duration(aud) + 0.3
        src = colorfact.render_wide(sc, data["label"], fdir, w, h, dur)
        video.make_clip(src, aud, clip, w, h, sc["narration"] if subs else "", None, None, zoom=False, frames=True,
                        fps_in=colorlong.FPS, sub_y=0.80)
        shutil.rmtree(fdir, ignore_errors=True)
        clips.append(clip)
        durs.append(_probe_dur(clip))
        print(f"[{pid}] Scene {i + 1}/{len(data['scenes'])} selesai ({sc['kind']})")
    final = os.path.join(out, "final.mp4")
    video.concat(clips, os.path.join(out, "list.txt"), final)
    real = video._duration(final)
    print(f"[{pid}] Durasi video: {_fmt_ts(real)} ({real:.1f} detik), {w}x{h}")
    need = float(ccfg.get("min_seconds", 185))
    if real < need:
        raise RuntimeError(f"Video hanya {real:.0f} detik (< {need:.0f}). Upload dibatalkan agar tidak dihitung sebagai Short / "
                           "tanpa jam tayang. Coba tema lain atau tambah 'facts' di config.json.")
    data["description"] = data["description"].replace("{CHAPTERS}", "Chapters:\n" + colorfact.chapters(data["scenes"], durs))

    if os.environ.get("UPLOAD_YOUTUBE") == "0":
        print(f"[{pid}] 🧪 DRY-RUN: upload dilewati. Video: {final}")
        _manual_ref(pid, tid, data, final)
        return f"[{pid}] DRY-RUN video tersimpan: {final} ({_fmt_ts(real)}) | tema '{theme}' | artikel sumber: {data.get('source') or '(tidak ada)'}"

    vid = upload_youtube.upload(final, data, ccfg["privacy"], ccfg["token_env"], publish_at=None)
    print(f"[{pid}] ✅ Terupload: https://youtube.com/watch?v={vid}")
    used.add(tid)
    try:
        db.log_post(ccfg["log_country"], tid, data["title"], vid)
    except Exception as e:  # noqa: BLE001
        print(f"[{pid}] ⚠️ Gagal mencatat ke database (video tetap terupload): {str(e)[:150]}")
    return (f"[{pid}] https://youtube.com/watch?v={vid} — {data['title']} ({_fmt_ts(real)}, privacy: {ccfg['privacy']})"
            f" | tema '{theme}' | artikel sumber: {data.get('source') or '(tidak ada)'}")


def _color_topic(item: str) -> str:
    """ID catatan untuk satu item: warna tunggal atau 'A vs B'."""
    if colorvs.is_versus(item):
        return colorvs.pair_topic(item)
    return colormix.topic_id(colormix.parse_color(item)[0])


def _color_jobs(cfg: dict, ccfg: dict, dry_run: bool):
    """Daftar (id, fungsi) untuk mode color_mix.
    - Kolom warna diisi: item yang sudah ada di database dilewati (kecuali FORCE=1), sisanya dibatasi max_per_run.
    - Kolom kosong: otomatis 1 video warna tunggal + 1 video versus (bila max_per_run >= 2) yang belum pernah dibuat."""
    try:
        used = set(db.used_topics(ccfg["log_country"]))
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ Riwayat warna tidak terbaca ({str(e)[:100]}). Lanjut tanpa riwayat.")
        used = set()
    limit = int(ccfg["max_per_run"])
    force = os.environ.get("FORCE") == "1"
    raw = colormix.requested_colors(os.environ.get("COLORS", ""), 50)
    items = []
    if raw:
        for it in raw:
            try:
                tid = _color_topic(it)
            except ValueError as e:
                print(f"⚠️ Dilewati: {e}")
                continue
            if tid in used and not force:
                print(f"⏭️ '{it}' sudah pernah dibuat (tercatat di database). Dilewati. Pakai force untuk membuat ulang.")
                continue
            items.append(it)
        if len(items) > limit:
            print(f"⚠️ {len(items)} item, dibatasi {limit} per run. Sisanya diabaikan.")
        items = items[:limit]
    else:
        taken = set(used)
        single = colormix.pick_any(taken)
        pair = colorvs.pick_pair(taken)
        if single:
            items.append(single)
            taken.add(colormix.topic_id(single))
        if pair and len(items) < limit:
            items.append(pair)
            taken.add(colorvs.pair_topic(pair))
        while len(items) < limit:  # salah satu jenis habis: isi dengan jenis yang masih ada
            nxt = colormix.pick_any(taken)
            if nxt:
                items.append(nxt)
                taken.add(colormix.topic_id(nxt))
                continue
            nxt = colorvs.pick_pair(taken)
            if not nxt:
                break
            items.append(nxt)
            taken.add(colorvs.pair_topic(nxt))
        print(f"ℹ️ Kolom warna kosong, otomatis memilih: {items}")
    return [(f"{ccfg['id']}:{it}", (lambda it=it: _process_color(it, ccfg, used))) for it in items]


# ------------------------------------------------------------------ mode slime_mix (animasi tanpa suara)
def slime_cfg(cfg: dict) -> dict:
    """Pengaturan slime_mix: dasarnya sama dengan color_mix (token, jadwal, privasi), bisa ditimpa lewat blok "slime_mix" di config.json."""
    return {**color_cfg(cfg), "id": "slime_mix", "max_per_run": 1, "narration": True, "voice_pitch": 1.3, **cfg.get("slime_mix", {})}


def _slime_topic(label: str) -> str:
    return "slime:" + colormix.topic_id(label)   # dicatat terpisah dari video color_mix biasa


def _slime_pick(taken: set):
    """Warna berikutnya (2-4 bahan) yang belum dibuat sebagai video slime."""
    for name in list(colormix.FRIENDLY) + list(colormix.EXTRA):
        label, spoken, rgb = colormix.parse_color(name)
        if _slime_topic(label) in taken:
            continue
        if len(colormix.composition(label, spoken, rgb)["paint_keys"]) >= 2:
            return name
    return None


def _slime_narration(ccfg: dict):
    """Pengaturan narasi untuk slime.render (None = video tanpa suara). Kunci config: "narration": true/false, "voice", "voice_pitch"."""
    if not ccfg.get("narration", True):
        return None
    return {"voice": ccfg.get("voice"), "pitch": float(ccfg.get("voice_pitch", 1.3))}


def _slime_meta(c: dict, ccfg: dict) -> dict:
    paint_line, screen_line = colormix._lines(c)
    title, desc = colormix.make_meta(c, paint_line, screen_line)
    lab = c["label"]
    desc = desc.replace("Here is the exact recipe.", "Watch the little slime wizard mix it step by step!" if ccfg.get("narration", True)
                        else "Watch the little slime wizard mix it step by step - no talking, just magic!", 1)
    return {
        "title": title, "description": desc,
        "tags": ["color mixing", "how to mix colors", f"how to make {lab.lower()}", f"{lab.lower()} color mix", "slime", "satisfying",
                 "learn colors", "art for kids", lab.lower()],
        "category": ccfg["category"], "made_for_kids": bool(ccfg.get("made_for_kids", False)),
    }


def _process_slime(item: str, ccfg: dict, used: set) -> str:
    pid = ccfg["id"]
    label, spoken, rgb = colormix.parse_color(item)
    c = colormix.composition(label, spoken, rgb)
    tid = _slime_topic(label)
    print(f"\n{'='*60}\n\U0001F9D9 MEMULAI MODE: {pid.upper()} -> {label} ({c['hex']})\n{'='*60}")
    print(f"[{pid}] Cat: {c['paint']}")
    if len(c["paint_keys"]) < 2:
        print(f"[{pid}] ⚠️ '{label}' hanya 1 bahan cat; videonya akan sangat singkat.")
    data = _slime_meta(c, ccfg)
    out = os.path.join(OUT_DIR, pid, tid.replace(":", "_").replace("#", "x"))
    os.makedirs(out, exist_ok=True)
    final = os.path.join(out, "final.mp4")
    narr = _slime_narration(ccfg) if slime.DEFAULT_BG else None   # narasi hanya untuk tata letak latar gambar
    dur = slime.render(c, final, ccfg["width"], ccfg["height"], bg_image=slime.DEFAULT_BG, narration=narr)
    shutil.rmtree(os.path.join(out, "vo"), ignore_errors=True)
    print(f"[{pid}] Video selesai ({dur:.1f} detik, {'dengan narasi' if narr else 'tanpa narasi'}): {final}")

    langs = _slime_langs(ccfg) if narr else []   # judul/deskripsi lokal tetap; berkas subtitle hanya bila "subtitles": true
    srts = _slime_subtitles(c, out, langs) if ccfg.get("subtitles", False) else {}
    loc = {}
    for lg in langs:
        lm = slime_i18n.localized(c, lg)
        if lm:
            loc[lg] = {"title": lm[0], "description": lm[1]}
    if loc:
        data["localizations"], data["default_language"] = loc, "en"
    if srts:
        print(f"[{pid}] Subtitle dibuat: {', '.join(srts)} (berkas subtitle_<bahasa>.srt di {out})")

    if os.environ.get("UPLOAD_YOUTUBE") == "0":
        print(f"[{pid}] 🧪 DRY-RUN: upload dilewati. Video: {final}")
        _manual_ref(pid, tid, data, final)
        return f"[{pid}] DRY-RUN video tersimpan: {final}"

    slot = _next_slot(ccfg, ccfg["log_country"])
    vid = upload_youtube.upload(final, data, ccfg["privacy"], ccfg["token_env"], publish_at=slot[0] if slot else None)
    if slot:
        _log_sched(ccfg["log_country"], slot[0], vid)
    print(f"[{pid}] ✅ Terupload: https://youtube.com/shorts/{vid}" + (f" (tayang publik {slot[1]})" if slot else ""))
    used.add(tid)
    try:
        db.log_post(ccfg["log_country"], tid, data["title"], vid)
    except Exception as e:  # noqa: BLE001
        print(f"[{pid}] ⚠️ Gagal mencatat ke database (video tetap terupload): {str(e)[:150]}")
    _upload_slime_captions(pid, vid, c, srts, ccfg)
    return f"[{pid}] https://youtube.com/shorts/{vid} — {data['title']} ({'tayang ' + slot[1] if slot else 'privacy: ' + ccfg['privacy']})"


LANG_NAME = {"en": "English", "id": "Indonesian", "es": "Spanish", "pt": "Portuguese", "fr": "French", "de": "German",
             "hi": "Hindi", "ja": "Japanese", "ko": "Korean", "ar": "Arabic", "tr": "Turkish"}


def _slime_langs(ccfg: dict) -> list:
    """Bahasa subtitle/judul dari config "caption_langs" (default id, es, pt). [] = tanpa subtitle. Tiap track memakai sekitar 400 unit kuota API."""
    raw = ccfg.get("caption_langs", ["id", "es", "pt"]) or []
    ok = [x for x in raw if x in slime_i18n.SUPPORTED]
    for x in raw:
        if x not in slime_i18n.SUPPORTED:
            print(f"⚠️ Bahasa subtitle '{x}' belum didukung (tersedia: {', '.join(slime_i18n.SUPPORTED)}). Dilewati.")
    return ok


def _slime_subtitles(c: dict, out: str, langs: list) -> dict:
    """Tulis berkas .srt per bahasa ke folder output; kembalikan {bahasa: isi srt}."""
    cues = slime.caption_cues()
    res = {}
    if not cues:
        return res
    for lg in langs:
        txt = slime_i18n.srt(c, cues, lg)
        res[lg] = txt
        with open(os.path.join(out, f"subtitle_{lg}.srt"), "w", encoding="utf-8") as f:
            f.write(txt)
    return res


def _upload_slime_captions(pid: str, vid: str, c: dict, srts: dict, ccfg: dict) -> None:
    """Unggah track subtitle. Video sudah tayang/terjadwal: kegagalan di sini hanya peringatan, bukan error run."""
    for lg, txt in srts.items():
        try:
            upload_youtube.upload_caption(vid, lg, txt, ccfg["token_env"], LANG_NAME.get(lg, lg))
            print(f"[{pid}] 💬 Subtitle {lg} terpasang.")
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            print(f"[{pid}] ⚠️ Subtitle {lg} gagal: {msg[:160]}")
            if any(k in msg for k in ("insufficientPermissions", "invalid_scope", "forbidden", "403", "quota")):
                print(f"[{pid}] ℹ️ Token {ccfg['token_env']} belum punya izin subtitle (youtube.force-ssl) atau kuota habis. "
                      "Buat ulang refresh token dengan scope youtube.upload DAN youtube.force-ssl. Subtitle lain dilewati; "
                      "berkas .srt ada di folder output (artifact) untuk dipasang manual di YouTube Studio.")
                break


def _slime_jobs(ccfg: dict):
    """Kolom colors diisi: tiap warna tunggal (versus diabaikan), yang sudah ada di database dilewati kecuali FORCE=1.
    Kolom kosong: otomatis warna 2-4 bahan yang belum pernah dibuat. Dibatasi max_per_run."""
    used = _used_color_topics(ccfg)
    limit = int(ccfg["max_per_run"])
    force = os.environ.get("FORCE") == "1"
    raw = colormix.requested_colors(os.environ.get("COLORS", ""), 50)
    items = []
    if raw:
        for it in raw:
            if colorvs.is_versus(it):
                print(f"⚠️ '{it}' dilewati: slime_mix hanya untuk warna tunggal.")
                continue
            try:
                tid = _slime_topic(colormix.parse_color(it)[0])
            except ValueError as e:
                print(f"⚠️ Dilewati: {e}")
                continue
            if tid in used and not force:
                print(f"⏭️ '{it}' sudah pernah dibuat sebagai video slime. Dilewati. Pakai force untuk membuat ulang.")
                continue
            items.append(it)
        items = items[:limit]
    else:
        taken = set(used)
        while len(items) < limit:
            nxt = _slime_pick(taken)
            if not nxt:
                break
            items.append(nxt)
            taken.add(_slime_topic(colormix.parse_color(nxt)[0]))
        print(f"ℹ️ Kolom warna kosong, otomatis memilih: {items}")
    return [(f"{ccfg['id']}:{it}", (lambda it=it: _process_slime(it, ccfg, used))) for it in items]


# ------------------------------------------------------------------ mode slime_compilation (video panjang -> jam tayang)
# Jam tayang dari Shorts TIDAK dihitung untuk syarat monetisasi. Kompilasi menggabungkan banyak episode slime jadi SATU video
# berdurasi > 3 menit (vertikal > 3 menit dianggap video biasa, bukan Shorts) supaya jam tayangnya terhitung.
def comp_cfg(cfg: dict) -> dict:
    """Dasar sama dengan slime_mix; timpa lewat blok "slime_compilation" di config.json (episodes, fade, narration, caption_langs, ...)."""
    return {**slime_cfg(cfg), "id": "slime_compilation", "max_per_run": 1, "episodes": 12, "fade": 0.35,
            "min_seconds": 185, **cfg.get("slime_compilation", {})}


def _comp_done(used: set, prefix: str = "slimecomp:") -> set:
    """Warna yang sudah masuk kompilasi sebelumnya (topik 'slimecomp:orange+green+...' / 'colorcomp:...')."""
    done = set()
    for t in used:
        if t.startswith(prefix):
            done.update(t.split(":", 1)[1].split("+"))
    return done


def _comp_pick(used: set, n: int, prefix: str = "slimecomp:", made_topic=None) -> list:
    """n warna (2-4 bahan) yang belum masuk kompilasi; yang sudah pernah jadi video tunggal didahulukan."""
    made_topic = made_topic or _slime_topic
    done = _comp_done(used, prefix)
    made, fresh = [], []
    for name in list(colormix.FRIENDLY) + list(colormix.EXTRA):
        label, spoken, rgb = colormix.parse_color(name)
        if colormix.topic_id(label).split(":", 1)[1] in done:
            continue
        if len(colormix.composition(label, spoken, rgb)["paint_keys"]) < 2:
            continue
        (made if made_topic(label) in used else fresh).append(name)
    return (made + fresh)[:n]


def _probe_dur(path: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def _fmt_ts(x: float) -> str:
    x = int(x)
    return f"{x // 3600}:{x % 3600 // 60:02d}:{x % 60:02d}" if x >= 3600 else f"{x // 60}:{x % 60:02d}"


def _comp_meta(comps: list, chapters: list, ccfg: dict, who: str = "slime") -> dict:
    n = len(comps)
    names = ", ".join(c["label"] for c in comps[:3])
    cal = who == "cal"
    title = (f"How to Mix {n} Colors \U0001F3A8 {names} & More | Color Mixing with Cal" if cal else
             f"How to Mix {n} Colors \U0001F3A8 {names} & More | Slime Wizard Color Mixing")[:100]
    lines = [f"{_fmt_ts(st)} {comps[i]['label']} ({colormix._main_parts(comps[i])})" for st, i in chapters]
    intro = (f"Learn how to mix {n} colors step by step with Cal! Exact paint percentages for every color. \U0001F4C5\U0001F3A8" if cal else
             f"Watch the little slime wizard mix {n} colors step by step! \U0001F9D9\U0001F3A8")
    desc = (intro + "\n\nCHAPTERS\n" + "\n".join(lines) +
            "\n\nTry it yourself with real paint and tell us what you get!\n"
            "\U0001F449 Which color should we mix next? Comment below.\n\nSubscribe for more color recipes.\n\n"
            "#colormixing #learncolors #artforkids #slime")
    return {"title": title, "description": desc, "shorts": False,
            "tags": ["color mixing", "how to mix colors", "learn colors", "color mixing for kids", "slime", "satisfying", "art for kids",
                     "paint mixing", "color compilation"] + [c["label"].lower() for c in comps[:5]],
            "category": ccfg["category"], "made_for_kids": bool(ccfg.get("made_for_kids", False))}


def _process_compilation(items: list, ccfg: dict, used: set) -> str:
    pid = ccfg["id"]
    comps = []
    for name in items:
        label, spoken, rgb = colormix.parse_color(name)
        comps.append(colormix.composition(label, spoken, rgb))
    n = len(comps)
    keys = [colormix.topic_id(c["label"]).split(":", 1)[1] for c in comps]
    tid = "slimecomp:" + "+".join(keys)
    print(f"\n{'='*60}\n\U0001F9D9 MEMULAI MODE: {pid.upper()} -> {n} episode: {', '.join(c['label'] for c in comps)}\n{'='*60}")
    out = os.path.join(OUT_DIR, pid, f"comp_{keys[0]}_{n}")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    narr = _slime_narration(ccfg) if slime.DEFAULT_BG else None
    fade = float(ccfg.get("fade", 0.35))
    eps, cues_all, durs = [], [], []
    for i, c in enumerate(comps):
        epd = os.path.join(out, "eps", f"ep{i + 1:02d}")
        os.makedirs(epd, exist_ok=True)
        f = os.path.join(epd, "final.mp4")
        slime.render(c, f, ccfg["width"], ccfg["height"], bg_image=slime.DEFAULT_BG, narration=narr,
                     cta=(i == n - 1), fade=fade, seed=11 + i)       # ajakan subscribe hanya di episode terakhir
        shutil.rmtree(os.path.join(epd, "vo"), ignore_errors=True)
        cues_all.append(list(slime.caption_cues()))
        durs.append(_probe_dur(f))
        eps.append(f)
        print(f"[{pid}] Episode {i + 1}/{n} {c['label']}: {durs[-1]:.1f} detik")

    starts, t = [], 0.0
    for d in durs:
        starts.append(t)
        t += d
    total = t
    final = os.path.join(out, "final.mp4")
    lst = os.path.join(out, "list.txt")
    with open(lst, "w", encoding="utf-8") as fh:
        fh.write("".join(f"file '{os.path.abspath(f)}'\n" for f in eps))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", final], check=True)
    shutil.rmtree(os.path.join(out, "eps"), ignore_errors=True)
    os.remove(lst)
    real = _probe_dur(final)
    print(f"[{pid}] Kompilasi selesai: {real:.1f} detik ({_fmt_ts(real)}), {n} episode -> {final}")
    need = float(ccfg.get("min_seconds", 185))
    short_warn = real < need
    if short_warn:
        print(f"[{pid}] ⚠️ Durasi {real:.0f} detik < {need:.0f}: vertikal di bawah 3 menit dianggap SHORTS (jam tayang tidak terhitung). Tambah episode.")

    chapters = [(starts[i], i) for i in range(n)]
    data = _comp_meta(comps, chapters, ccfg)
    langs = _slime_langs(ccfg) if narr else []
    srts, loc = {}, {}
    items_srt = [(comps[i], cues_all[i], starts[i]) for i in range(n)]
    for lg in langs:
        if ccfg.get("subtitles", False):          # berkas subtitle hanya dibuat bila diminta ("subtitles": true)
            txt = slime_i18n.srt_multi(items_srt, lg)
            srts[lg] = txt
            with open(os.path.join(out, f"subtitle_{lg}.srt"), "w", encoding="utf-8") as fh:
                fh.write(txt)
        lm = slime_i18n.localized_comp(comps, chapters, lg)
        if lm:
            loc[lg] = {"title": lm[0], "description": lm[1]}
    if loc:
        data["localizations"], data["default_language"] = loc, "en"
    if srts:
        print(f"[{pid}] Subtitle dibuat: {', '.join(srts)} (berkas subtitle_<bahasa>.srt di {out})")

    if os.environ.get("UPLOAD_YOUTUBE") == "0":
        print(f"[{pid}] 🧪 DRY-RUN: upload dilewati. Video: {final}")
        _manual_ref(pid, tid, data, final)
        return f"[{pid}] DRY-RUN video tersimpan: {final} ({_fmt_ts(real)}, {n} episode)" + (" ⚠️ < 3 menit" if short_warn else "")
    if short_warn:
        return f"[{pid}] ERROR: durasi {real:.0f} detik < {need:.0f} (akan dianggap Shorts). Upload dibatalkan; tambah episode (config episodes / kolom colors)."

    vid = upload_youtube.upload(final, data, ccfg["privacy"], ccfg["token_env"], publish_at=None)
    print(f"[{pid}] ✅ Terupload: https://youtube.com/watch?v={vid}")
    used.add(tid)
    try:
        db.log_post(ccfg["log_country"], tid, data["title"], vid)
    except Exception as e:  # noqa: BLE001
        print(f"[{pid}] ⚠️ Gagal mencatat ke database (video tetap terupload): {str(e)[:150]}")
    _upload_slime_captions(pid, vid, comps[0], srts, ccfg)
    return f"[{pid}] https://youtube.com/watch?v={vid} — {data['title']} ({_fmt_ts(real)}, privacy: {ccfg['privacy']})"


def _comp_jobs(ccfg: dict):
    """Kolom colors diisi: urutan warna sesuai input (min 2 bahan, maks 30). Kosong: otomatis 'episodes' warna yang belum pernah
    masuk kompilasi (yang sudah jadi Shorts slime didahulukan)."""
    used = _used_color_topics(ccfg)
    n = int(ccfg.get("episodes", 12))
    raw = colormix.requested_colors(os.environ.get("COLORS", ""), 30)
    items = []
    if raw:
        for it in raw:
            if colorvs.is_versus(it):
                print(f"⚠️ '{it}' dilewati: kompilasi hanya untuk warna tunggal.")
                continue
            try:
                label, spoken, rgb = colormix.parse_color(it)
            except ValueError as e:
                print(f"⚠️ Dilewati: {e}")
                continue
            if len(colormix.composition(label, spoken, rgb)["paint_keys"]) < 2:
                print(f"⚠️ '{it}' dilewati: hanya 1 bahan cat.")
                continue
            items.append(it)
    else:
        items = _comp_pick(used, n)
        print(f"ℹ️ Kolom warna kosong, otomatis memilih {len(items)} warna: {items}")
    if not items:
        return []
    return [(f"{ccfg['id']}:{len(items)}", (lambda it=items: _process_compilation(it, ccfg, used)))]


def comp_color_cfg(cfg: dict) -> dict:
    """Kompilasi versi maskot Cal (video color_mix asli). Timpa lewat blok "color_compilation" di config.json."""
    return {**color_cfg(cfg), "id": "color_compilation", "max_per_run": 1, "episodes": 8, "min_seconds": 185, "style": "kids",
            "scenes": ["hook", "guess", "mix", "screen", "fact", "recap"], **cfg.get("color_compilation", {})}


def _process_color_compilation(items: list, ccfg: dict, used: set) -> str:
    pid = ccfg["id"]
    comps = []
    for name in items:
        label, spoken, rgb = colormix.parse_color(name)
        comps.append(colormix.composition(label, spoken, rgb))
    n = len(comps)
    keys = [colormix.topic_id(c["label"]).split(":", 1)[1] for c in comps]
    tid = "colorcomp:" + "+".join(keys)
    print(f"\n{'='*60}\n\U0001F4C5 MEMULAI MODE: {pid.upper()} (Cal) -> {n} warna: {', '.join(c['label'] for c in comps)}\n{'='*60}")
    out = os.path.join(OUT_DIR, pid, f"comp_{keys[0]}_{n}")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    cal = mascot.prepare("modern", "Colors", os.path.join(out, "cal"))
    w, h = ccfg["width"], ccfg["height"]
    keep = list(ccfg.get("scenes") or ["hook", "guess", "mix", "screen", "fact", "recap"])
    clips, starts, tcur = [], [], 0.0
    for ei, c in enumerate(comps):
        data = colormix.generate(c, "kids")            # AI bila tersedia, otomatis templat bila tidak
        suggest = colormix.suggestions(c["label"], used)
        last = ei == n - 1
        scs = [s for s in colorlong.scenes(c, data) if s["kind"] in keep or (last and s["kind"] == "cta")]
        starts.append(tcur)
        for si, sc in enumerate(scs):
            base = os.path.join(out, f"e{ei}s{si}")
            aud, clip, fdir = base + ".mp3", base + ".mp4", base + "_f"
            tts.make_voice(sc["narration"], ccfg["voice"], aud)
            dur = video._duration(aud)
            src = colorlong.render(sc["kind"], c, fdir, w, h, dur + 0.3, suggest)
            video.make_clip(src, aud, clip, w, h, sc["narration"], cal, None, zoom=False, frames=True, fps_in=colorlong.FPS)
            shutil.rmtree(fdir, ignore_errors=True)
            clips.append(clip)
            tcur += video._duration(clip)
        print(f"[{pid}] Episode {ei + 1}/{n} {c['label']} selesai ({len(scs)} scene, mulai {_fmt_ts(starts[-1])})")
    final = os.path.join(out, "final.mp4")
    video.concat(clips, os.path.join(out, "list.txt"), final)
    real = video._duration(final)
    print(f"[{pid}] Kompilasi selesai: {real:.1f} detik ({_fmt_ts(real)}), {n} warna -> {final}")
    need = float(ccfg.get("min_seconds", 185))
    short_warn = real < need
    if short_warn:
        print(f"[{pid}] ⚠️ Durasi {real:.0f} detik < {need:.0f}: vertikal di bawah 3 menit dianggap SHORTS (jam tayang tidak terhitung). Tambah warna.")
    for f in os.listdir(out):                          # buang klip sementara supaya artifact kecil
        if re.match(r"e\d+s\d+", f):
            os.remove(os.path.join(out, f))
    data = _comp_meta(comps, [(starts[i], i) for i in range(n)], ccfg, who="cal")

    if os.environ.get("UPLOAD_YOUTUBE") == "0":
        print(f"[{pid}] 🧪 DRY-RUN: upload dilewati. Video: {final}")
        _manual_ref(pid, tid, data, final)
        return f"[{pid}] DRY-RUN video tersimpan: {final} ({_fmt_ts(real)}, {n} warna)" + (" ⚠️ < 3 menit" if short_warn else "")
    if short_warn:
        return f"[{pid}] ERROR: durasi {real:.0f} detik < {need:.0f} (akan dianggap Shorts). Upload dibatalkan; tambah warna (config episodes / kolom colors)."
    vid = upload_youtube.upload(final, data, ccfg["privacy"], ccfg["token_env"], publish_at=None)
    print(f"[{pid}] ✅ Terupload: https://youtube.com/watch?v={vid}")
    used.add(tid)
    try:
        db.log_post(ccfg["log_country"], tid, data["title"], vid)
    except Exception as e:  # noqa: BLE001
        print(f"[{pid}] ⚠️ Gagal mencatat ke database (video tetap terupload): {str(e)[:150]}")
    return f"[{pid}] https://youtube.com/watch?v={vid} — {data['title']} ({_fmt_ts(real)}, privacy: {ccfg['privacy']})"


def _comp_color_jobs(ccfg: dict):
    """Kolom colors diisi: urutan sesuai input (min 2 bahan, maks 30). Kosong: otomatis 'episodes' warna yang belum masuk kompilasi Cal
    (yang sudah pernah jadi video color_mix tunggal didahulukan)."""
    used = _used_color_topics(ccfg)
    n = int(ccfg.get("episodes", 8))
    raw = colormix.requested_colors(os.environ.get("COLORS", ""), 30)
    items = []
    if raw:
        for it in raw:
            if colorvs.is_versus(it):
                print(f"⚠️ '{it}' dilewati: kompilasi hanya untuk warna tunggal.")
                continue
            try:
                label, spoken, rgb = colormix.parse_color(it)
            except ValueError as e:
                print(f"⚠️ Dilewati: {e}")
                continue
            if len(colormix.composition(label, spoken, rgb)["paint_keys"]) < 2:
                print(f"⚠️ '{it}' dilewati: hanya 1 bahan cat.")
                continue
            items.append(it)
    else:
        items = _comp_pick(used, n, "colorcomp:", colormix.topic_id)
        print(f"ℹ️ Kolom warna kosong, otomatis memilih {len(items)} warna: {items}")
    if not items:
        return []
    return [(f"{ccfg['id']}:{len(items)}", (lambda it=items: _process_color_compilation(it, ccfg, used)))]


def main() -> int:
    cfg = load_cfg()
    tz = ZoneInfo(cfg["timezone"])
    now = dt.datetime.now(tz)
    kind = (os.environ.get("PROFILE_KIND") or "history").strip().lower()
    is_fact = kind == "color_fact"
    is_slime = kind == "slime_mix"
    is_comp = kind == "slime_compilation"
    is_ccomp = kind == "color_compilation"
    is_color = kind in ("color_mix", "color_fact", "slime_mix", "slime_compilation", "color_compilation")
    dry_run = os.environ.get("UPLOAD_YOUTUBE") == "0"
    # color_mix selalu dijalankan manual: cek jam ramai & kuota harian dilewati. Dry-run juga tidak memposting.
    force = os.environ.get("FORCE") == "1" or dry_run or is_color
    if dry_run:
        print("🧪 MODE DRY-RUN: video dibuat tapi TIDAK diunggah ke YouTube/Facebook.")
    if is_color:
        print("🎨 MODE COLOR_FACT: video fakta tentang tema warna." if is_fact else
              "📅 MODE COLOR_COMPILATION: gabungan banyak video color_mix (maskot Cal) jadi satu video panjang (untuk jam tayang)." if is_ccomp else
              "🧙 MODE SLIME_COMPILATION: gabungan banyak episode slime jadi satu video panjang (untuk jam tayang)." if is_comp else
              "🧙 MODE SLIME_MIX: animasi slime penyihir tanpa suara." if is_slime else "🎨 MODE COLOR_MIX: hanya membuat video komposisi warna.")

    # Dengan schedule_times, jam tayang diatur YouTube: run harian tidak perlu menunggu jam ramai.
    if not force and not cfg.get("schedule_times") and now.hour not in cfg.get("peak_hours", []):
        msg = f"Jam {now.hour} bukan jam ramai {cfg.get('peak_hours', [])} ({cfg['timezone']})."
        print(msg)
        write_report([f"SKIP: {msg}"])
        return 0

    if not force and db.posted_today(cfg["country"], tz) >= cfg["max_posts_per_day"]:
        msg = "Kuota harian tercapai. Lewati."
        print(msg)
        write_report(["SKIP: Kuota harian tercapai"])
        return 0

    ccfg = fact_cfg(cfg) if is_fact else comp_color_cfg(cfg) if is_ccomp else comp_cfg(cfg) if is_comp else slime_cfg(cfg) if is_slime else color_cfg(cfg)
    if not dry_run:
        # Cek token YouTube dulu: kalau mati, jangan buang kuota Gemini/Cloudflare untuk video yang tak bisa diunggah.
        token_env = ccfg["token_env"] if is_color else "YT_REFRESH_TOKEN"
        try:
            upload_youtube.check_auth(token_env)
            print(f"✅ Token YouTube valid ({token_env}).")
        except Exception as e:  # noqa: BLE001
            msg = (f"TOKEN YOUTUBE BERMASALAH ({token_env}): {str(e)[:200]}\n"
                   "Buat ulang refresh token (OAuth Playground) dan pastikan app OAuth berstatus 'In production'.")
            print("\n⛔", msg)
            write_report([msg])
            write_summary("Run gagal: token YouTube", [msg.replace("\n", " ")])
            # Kegagalan diberitahukan lewat email GitHub (exit 1), bukan email bot.
            return 1

    if is_color:
        jobs = _fact_jobs(ccfg) if is_fact else _comp_color_jobs(ccfg) if is_ccomp else _comp_jobs(ccfg) if is_comp else _slime_jobs(ccfg) if is_slime else _color_jobs(cfg, ccfg, dry_run)
    else:
        profiles = cfg.get("profiles")
        if not profiles:
            profiles = [{"id": "default", "source": cfg.get("source", "history"),
                         "language": cfg.get("language", "English"), "niche": cfg.get("niche", ""),
                         "angle": cfg.get("angle", ""), "scenes": cfg.get("scenes", 5),
                         "width": cfg.get("width", 1080), "height": cfg.get("height", 1920),
                         "voice": cfg.get("voice", "en_US-ryan-high")}]
        jobs = [(p.get("id", "default"), (lambda p=p: _process_one_profile(p, cfg, tz, force))) for p in profiles]

    results = []
    for n, (pid, job) in enumerate(jobs):
        if not force and db.posted_today(cfg["country"], tz) >= cfg["max_posts_per_day"]:
            print("Kuota harian tercapai. Stop.")
            results.append(f"[{pid}] Kuota tercapai")
            continue

        try:
            results.append(job())
        except Exception as e:  # noqa: BLE001
            tb = traceback.format_exc()
            root_cause = tb.strip().split("\n")[-1]
            print(f"\n❌ GAGAL di mode {pid}: {root_cause}")
            results.append(f"[{pid}] ERROR: {root_cause}")

            # Batas upload YouTube berlaku untuk seluruh channel: job berikutnya pasti gagal juga.
            if "uploadLimitExceeded" in root_cause or "exceeded the number of videos" in root_cause:
                print("\n⛔ BATAS UPLOAD YOUTUBE TERCAPAI. Menghentikan pipeline untuk menghemat resource.")
                for later_id, _ in jobs[n + 1:]:
                    results.append(f"[{later_id}] DIBATALKAN: batas upload YouTube tercapai.")
                break

    if not jobs:
        results.append("Tidak ada tema yang bisa dibuat (antrean otomatis habis). Isi tema di kolom 'colors'." if is_fact else
                       "Tidak ada yang dikerjakan (daftar kosong). Semua warna populer sudah pernah dibuat?")

    write_report(results)
    write_summary("Hasil run" + (f" {kind}" if is_color else "") + (" (dry-run)" if dry_run else ""), results)

    ok_count = sum(1 for r in results if "https://youtube.com/shorts/" in r or "https://youtube.com/watch?v=" in r or "DRY-RUN video" in r)
    print(f"\n🏁 SELESAI. Total video sukses: {ok_count}/{len(jobs)}")

    # Email bot HANYA untuk video yang berhasil diupload (lengkap dengan link).
    # Kegagalan sengaja tidak dikirim dari sini: run ditandai GAGAL (exit 1) dan GitHub yang mengirim email.
    up = sum(1 for r in results if "https://youtube.com/shorts/" in r)
    if up and not dry_run:
        tag = f"Shorts-ai {kind}" if is_color else "Shorts-ai"
        if up == len(jobs):
            subject = f"✅ {tag}: {up} video berhasil diupload"
        else:
            subject = f"⚠️ {tag}: {up}/{len(jobs)} video berhasil diupload (sebagian gagal)"
        notify.notify(subject, results)

    # Kode keluar 1 bila ada yang error: run ditandai GAGAL di GitHub, sehingga email notifikasi terkirim.
    failed = [r for r in results if "ERROR" in r or "DIBATALKAN" in r]
    if failed:
        print(f"⚠️ {len(failed)} job gagal -> run ditandai GAGAL agar kamu diberi tahu.")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        tb = traceback.format_exc()
        root_cause = tb.strip().split("\n")[-1]
        print(f"\n❌ FATAL ERROR: {root_cause}")
        write_report([f"FATAL ERROR: {root_cause}"])
        sys.exit(1)

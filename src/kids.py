"""Mode kids_trend: cerita anak ORISINAL berbahasa Indonesia, landscape 1920x1080, lebih dari 3 menit.

Alur: tema populer -> naskah baru -> gambar -> narasi -> video -> upload ke channel anak.

Video orang lain TIDAK diunduh dan isinya TIDAK disalin. Judul/tag dari YouTube hanya dipakai untuk
menghitung tema mana (dari daftar THEMES) yang sedang ramai; judul itu tidak pernah dikirim ke AI.

Pakai:  python -m src.kids            (UPLOAD_YOUTUBE=0 untuk tes tanpa upload)
"""
import datetime as dt
import math
import os
import random
import re
import shutil
import subprocess
import sys
import traceback

import requests
from PIL import Image, ImageDraw

from . import db, images, main as pipeline, mascot, notify, script_gen, tts, upload_youtube, video

API = "https://www.googleapis.com/youtube/v3/"
LOG = "KIDS"  # kolom "country" di tabel posts

DEFAULTS = {
    "token_env": "YT_REFRESH_TOKEN_KIDS",
    "voice": "id_ID-news_tts-medium",
    "voice_pitch": 1.12,
    "width": 1920,
    "height": 1080,
    "scenes": 22,
    "min_words": 430,
    "min_seconds": 185,
    "videos_per_run": 2,
    "auto_publish": False,  # False = tetap private untuk ditinjau; True = tayang publik sesuai schedule_times
    "schedule_times": ["12:00", "19:00"],
    "schedule_tz": "Asia/Jakarta",
    "search_queries": ["lagu anak indonesia", "cerita anak", "kartun edukasi anak"],
}

# tema -> kata pemicu di judul/tag video populer
THEMES = {
    "hewan di kebun binatang": ["hewan", "binatang", "gajah", "jerapah", "singa", "animal"],
    "hewan ternak": ["sapi", "ayam", "bebek", "kambing", "peternakan"],
    "hewan laut": ["ikan", "laut", "paus", "hiu", "gurita"],
    "dinosaurus": ["dinosaurus", "dino"],
    "serangga di taman": ["serangga", "kupu", "semut", "lebah"],
    "mengenal warna": ["warna", "color", "colour", "pelangi"],
    "berhitung": ["angka", "hitung", "berhitung", "number"],
    "mengenal huruf": ["huruf", "abjad", "abc", "alfabet", "membaca"],
    "mengenal bentuk": ["bentuk", "shape", "lingkaran", "segitiga"],
    "buah-buahan": ["buah", "apel", "pisang", "semangka", "fruit"],
    "sayur-sayuran": ["sayur", "wortel", "bayam"],
    "kendaraan": ["mobil", "kereta", "pesawat", "kapal", "truk", "bus", "kendaraan"],
    "profesi": ["dokter", "polisi", "pemadam", "guru", "petani", "profesi", "cita-cita"],
    "luar angkasa": ["planet", "bulan", "bintang", "roket", "angkasa"],
    "cuaca dan musim": ["hujan", "cuaca", "matahari", "awan", "angin"],
    "kebersihan diri": ["mandi", "sikat gigi", "cuci tangan", "bersih"],
    "tidur tepat waktu": ["tidur", "malam", "nina bobo", "dongeng"],
    "makanan sehat": ["makan", "sarapan", "susu", "sehat"],
    "kegiatan di sekolah": ["sekolah", "belajar", "paud", "tk"],
    "keluarga": ["keluarga", "ibu", "ayah", "adik", "kakak", "nenek", "kakek"],
}
LESSONS = ["mau berbagi", "berani mencoba", "berkata jujur", "sabar menunggu giliran", "saling menolong",
           "meminta maaf dan memaafkan", "mengucapkan terima kasih", "merapikan barang sendiri"]

CHARACTER = "Momo"
STYLE = ("cheerful children's picture book illustration, soft rounded shapes, bright pastel colors, "
         "friendly, no text, no letters, no logos, empty space at lower left")
# Kata yang membuat naskah ditolak (kekerasan/horor/merek & karakter terkenal)
BLOCKED = ["bunuh", "mati", "darah", "pisau", "pistol", "senjata", "hantu", "setan", "culik", "rokok", "judi",
           "upin", "ipin", "doraemon", "cocomelon", "nussa", "pinkfong", "baby shark", "mickey", "frozen",
           "elsa", "spiderman", "pokemon", "youtube kids", "tayo"]


# ------------------------------------------------------------------ tema
def _api(path: str, **params) -> dict:
    r = requests.get(API + path, params={**params, "key": os.environ["YOUTUBE_API_KEY"]}, timeout=30)
    r.raise_for_status()
    return r.json()


def popular_kids_videos(queries: list) -> list:
    """Metadata video 'dibuat untuk anak' yang banyak ditonton, terbit 60 hari terakhir. Hanya judul, tag, statistik."""
    after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    for q in queries:
        res = _api("search", part="id", q=q, type="video", order="viewCount", regionCode="ID",
                   relevanceLanguage="id", publishedAfter=after, maxResults=25, safeSearch="strict")
        ids += [i["id"]["videoId"] for i in res.get("items", [])]
    ids = list(dict.fromkeys(ids))
    out = []
    for k in range(0, len(ids), 50):
        res = _api("videos", part="snippet,status,statistics", id=",".join(ids[k:k + 50]))
        for it in res.get("items", []):
            if not it.get("status", {}).get("madeForKids"):
                continue
            sn = it["snippet"]
            out.append({"text": (sn["title"] + " " + " ".join(sn.get("tags", []))).lower(),
                        "views": int(it.get("statistics", {}).get("viewCount", 0))})
    return out


def rank_themes(videos: list) -> list:
    score = {t: 0.0 for t in THEMES}
    for v in videos:
        for theme, words in THEMES.items():
            if any(re.search(rf"\b{re.escape(w)}\b", v["text"]) for w in words):
                score[theme] += math.log10(v["views"] + 10)  # satu video viral tidak mendominasi
    names = list(THEMES)
    random.shuffle(names)
    return sorted(names, key=lambda t: score[t], reverse=True)


def used_ids() -> list:
    """Semua topik yang sudah diupload, terbaru dulu."""
    r = requests.get(db._url(), headers=db._h(), timeout=30,
                     params={"select": "topic_id", "country": f"eq.{LOG}", "order": "created_at.desc", "limit": 1000})
    r.raise_for_status()
    return [row["topic_id"] for row in r.json()]


def pick_topic(ranked: list, used: list):
    """Pasangan tema+pesan yang belum pernah dipakai. Tema yang paling lama tidak muncul didahulukan,
    lalu yang paling populer."""
    recent = [u.split(":")[1] for u in used if u.count(":") == 2]
    order = sorted(ranked, key=lambda t: (recent.count(t), ranked.index(t)))
    for theme in order:
        lessons = sorted(LESSONS, key=lambda ls: sum(u.endswith(":" + ls) for u in used))
        for lesson in lessons:
            tid = f"kids:{theme}:{lesson}"
            if tid not in used:
                return tid, theme, lesson
    return None


# ------------------------------------------------------------------ naskah
PROMPT = """Kamu penulis cerita anak usia 3-7 tahun. Tulis cerita ORISINAL dalam bahasa Indonesia yang sederhana.
Tokoh utama: {name}, makhluk kecil bulat berwarna hijau yang penuh rasa ingin tahu.
Tema pengetahuan: {theme}. Pesan moral: {lesson}.

Aturan:
- Jangan memakai karakter, lagu, lirik, merek, atau cerita yang sudah ada.
- Tanpa kekerasan, hal menakutkan, atau perilaku berbahaya.
- Fakta pengetahuan harus benar dan umum diketahui. Jangan mengarang angka.
- Ada awal, masalah kecil, usaha, penyelesaian, lalu rangkuman singkat.
- Sesekali ajukan pertanyaan untuk dijawab penonton dengan suara. Jangan minta komentar, like, atau subscribe.
- Tepat {n} adegan, tiap adegan 2-3 kalimat (20-28 kata). Total minimal {words} kata.

Balas HANYA JSON:
{{"title": "judul maks 60 huruf", "description": "2 kalimat", "tags": ["..."],
 "scenes": [{{"narration": "...", "image_prompt": "latar dan benda dalam bahasa Inggris, maks 25 kata, tanpa tokoh utama"}}]}}"""


def check_script(data: dict, min_words: int) -> str:
    """Kembalikan alasan penolakan, atau '' bila lolos."""
    scenes = data.get("scenes") or []
    if not data.get("title") or not scenes:
        return "judul atau adegan kosong"
    if not all(s.get("narration") and s.get("image_prompt") for s in scenes):
        return "ada adegan tanpa narasi/gambar"
    words = sum(len(s["narration"].split()) for s in scenes)
    if words < min_words:
        return f"terlalu pendek ({words} kata, minimal {min_words})"
    text = " ".join([data["title"], str(data.get("description", "")), str(data.get("tags", ""))]
                    + [s["narration"] + " " + s["image_prompt"] for s in scenes]).lower()
    bad = [w for w in BLOCKED if re.search(rf"\b{re.escape(w)}\b", text)]
    return f"kata terlarang: {bad}" if bad else ""


def write_script(theme: str, lesson: str, cfg: dict) -> dict:
    prompt = PROMPT.format(name=CHARACTER, theme=theme, lesson=lesson, n=cfg["scenes"], words=cfg["min_words"] + 40)
    for attempt in range(2):
        for provider in (script_gen._gemini, script_gen._groq, script_gen._cloudflare_text):
            text = provider(prompt)
            if not text:
                continue
            try:
                data = script_gen._parse(text)
                why = check_script(data, cfg["min_words"])
            except Exception as e:  # noqa: BLE001
                why = f"balasan tidak valid: {e}"
            if not why:
                return data
            print(f"⚠️ Naskah ditolak ({provider.__name__}, percobaan {attempt + 1}): {why}")
    raise RuntimeError("Tidak ada naskah yang lolos pemeriksaan")


# ------------------------------------------------------------------ suara, maskot, video
def make_voice(text: str, cfg: dict, path: str) -> None:
    """Suara Indonesia. Tidak memakai tts.make_voice karena pembersih teks & cadangannya berbahasa Inggris."""
    raw = os.path.splitext(path)[0] + "_raw.mp3"
    try:
        wav = os.path.splitext(path)[0] + ".wav"
        tts._run_piper(tts._ensure_model(cfg["voice"]), text, wav)
        tts._polish(wav, raw)
    except Exception as e:  # noqa: BLE001
        print("Piper gagal:", e, "-> pakai gTTS bahasa Indonesia")
        from gtts import gTTS
        gTTS(text, lang="id").save(raw)
    p = float(cfg["voice_pitch"])  # nada dinaikkan, tempo tetap
    video._run(["ffmpeg", "-y", "-i", raw, "-af",
                f"aresample=44100,asetrate={int(44100 * p)},aresample=44100,atempo={1 / p:.4f},apad=pad_dur=0.35",
                "-ar", "44100", "-ac", "1", "-b:a", "192k", path])


def draw_momo(folder: str) -> dict:
    """Maskot digambar dengan kode supaya selalu sama di semua adegan."""
    os.makedirs(folder, exist_ok=True)
    w, h = 340, 330
    body = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(body)
    ink, green = (35, 60, 50, 255), (126, 217, 140, 255)
    d.ellipse([60, 12, 110, 90], fill=green, outline=ink, width=7)
    d.ellipse([230, 12, 280, 90], fill=green, outline=ink, width=7)
    d.ellipse([20, 50, 320, 320], fill=green, outline=ink, width=8)
    d.ellipse([55, 190, 95, 218], fill=(255, 150, 160, 255))
    d.ellipse([245, 190, 285, 218], fill=(255, 150, 160, 255))
    paths = {}
    for key, blink, mouth in (("base", False, False), ("mouth", False, True),
                              ("blink", True, False), ("blinkmouth", True, True)):
        face = Image.new("RGBA", (200, 130))
        f = ImageDraw.Draw(face)
        for x in (45, 155):
            if blink:
                f.arc([x - 24, 20, x + 24, 56], 0, 180, fill=ink, width=8)
            else:
                f.ellipse([x - 22, 10, x + 22, 62], fill=ink)
                f.ellipse([x - 12, 18, x + 2, 32], fill=(255, 255, 255, 255))
        if mouth:
            f.ellipse([72, 70, 128, 120], fill=(150, 50, 60, 255), outline=ink, width=6)
        else:
            f.arc([68, 55, 132, 105], 20, 160, fill=ink, width=8)
        img = body.copy()
        img.alpha_composite(face, (70, 120))
        if key != "base":  # lapisan wajah menutupi wajah dasar
            img = img.crop((70, 120, 270, 250))
        paths[key] = os.path.join(folder, f"momo_{key}.png")
        img.save(paths[key])
    return {**paths, "w": w, "h": h, "face_x": 70, "face_y": 120}


def _subtitles(text: str, dur: float, w: int, h: int, base: str) -> list:
    parts = video._chunks(text, max_chars=38, max_words=7)
    total = sum(len(p) for p in parts) or 1
    t, out = 0.0, []
    for i, p in enumerate(parts):
        d = dur * len(p) / total
        tf = f"{base}_sub{i}.txt"
        with open(tf, "w", encoding="utf-8") as f:
            f.write(p)
        fs = int(min(h * 0.055, w * 0.68 / (0.65 * max(len(p), 1))))
        out.append(f"drawtext=fontfile={video.FONT}:textfile={tf}:expansion=none:fontsize={fs}:fontcolor=white:"
                   f"borderw=5:bordercolor=black:x=(w-text_w)/2+{int(w * 0.08)}:y={int(h * 0.88)}:"
                   f"enable='between(t,{t:.2f},{t + d:.2f})'")
        t += d
    return out


def make_clip(image: str, audio: str, out: str, w: int, h: int, text: str, momo: dict) -> None:
    dur = video._duration(audio)
    frames = int(dur * 30) + 1
    zw, zh = int(w * 1.5), int(h * 1.5)
    x0, y0 = 40, h - momo["h"] - 30
    bob = f"{y0}+8*sin(2*PI*t/2.2)"
    speak = mascot.expr(mascot.speech_intervals(audio))
    blink = mascot.expr(mascot.blink_intervals(dur))
    inputs = ["-i", image]
    for k in ("base", "mouth", "blink", "blinkmouth"):
        inputs += ["-loop", "1", "-framerate", "30", "-i", momo[k]]
    fx, fy = x0 + momo["face_x"], f"{bob}+{momo['face_y']}"
    graph = [
        f"[0:v]scale={zw}:{zh}:force_original_aspect_ratio=increase,crop={zw}:{zh},"
        f"zoompan=z='1+0.12*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps=30[bg]",
        f"[bg][1:v]overlay=x={x0}:y='{bob}':format=auto[a]",
        f"[a][2:v]overlay=x={fx}:y='{fy}':enable='{speak}*(1-{blink})':format=auto[b]",
        f"[b][3:v]overlay=x={fx}:y='{fy}':enable='(1-{speak})*{blink}':format=auto[c]",
        f"[c][4:v]overlay=x={fx}:y='{fy}':enable='{speak}*{blink}':format=auto[d]",
        "[d]" + ",".join(_subtitles(text, dur - 0.35, w, h, os.path.splitext(out)[0]) + ["format=yuv420p"]) + "[v]",
    ]
    video._run(["ffmpeg", "-y", *inputs, "-i", audio, "-filter_complex", ";".join(graph),
                "-map", "[v]", "-map", "5:a", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-t", f"{dur:.3f}", "-r", "30", out])


# ------------------------------------------------------------------ pipeline
def produce(tid: str, theme: str, lesson: str, cfg: dict, out: str, dry_run: bool) -> str:
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    data = write_script(theme, lesson, cfg)
    w, h = cfg["width"], cfg["height"]
    momo = draw_momo(os.path.join(out, "momo"))
    images.LAST_GOOD_IMAGE = None

    clips, ai_count = [], 0
    for i, sc in enumerate(data["scenes"]):
        img, aud, clip = (os.path.join(out, f"s{i:02d}.{e}") for e in ("png", "mp3", "mp4"))
        images.make_image(f"{sc['image_prompt']}. {STYLE}", img, w, h)
        ai_ok = images.LAST_GOOD_IMAGE == img  # hanya diisi bila AI benar-benar membuat gambar ini
        ai_count += ai_ok
        make_voice(sc["narration"], cfg, aud)
        make_clip(img, aud, clip, w, h, sc["narration"], momo)
        clips.append(os.path.abspath(clip))
        print(f"[kids] Adegan {i + 1}/{len(data['scenes'])} selesai{'' if ai_ok else ' (latar cadangan)'}")

    final = os.path.join(out, "final.mp4")
    video.concat(clips, os.path.join(out, "list.txt"), final)
    dur = video._duration(final)
    print(f"[kids] Durasi {dur:.1f} detik")

    # Gerbang mutu: jangan upload video yang terlalu pendek atau gambarnya banyak berulang/cadangan.
    problems = []
    if dur < cfg["min_seconds"]:
        problems.append(f"durasi {dur:.0f} detik < {cfg['min_seconds']}")
    if ai_count < 0.7 * len(clips):
        problems.append(f"gambar AI kurang ({ai_count} dari {len(clips)} adegan)")

    if dry_run:
        note = f" ⚠️ {'; '.join(problems)}" if problems else ""
        return f"[kids] DRY-RUN video tersimpan: {final} ({dur:.0f} detik){note}"
    if problems:
        raise RuntimeError("Upload dibatalkan: " + "; ".join(problems))

    meta = {
        "title": str(data["title"]).strip()[:95],
        "description": f"{data.get('description', '')}\n\nCerita bersama {CHARACTER}. Dibuat dengan bantuan AI.",
        "tags": [str(t)[:30] for t in data.get("tags", [])][:10],
        "category": "27",
        "shorts": False,
        "made_for_kids": True,
    }
    slot = pipeline._next_slot(cfg, LOG) if cfg["auto_publish"] else None
    vid = upload_youtube.upload(final, meta, "private", cfg["token_env"], publish_at=slot[0] if slot else None)
    db.log_post(LOG, tid, meta["title"], vid)
    if slot:
        pipeline._log_sched(LOG, slot[0], vid)
    when = f"tayang {slot[1]}" if slot else "private, menunggu ditinjau"
    return f"[kids] https://youtube.com/watch?v={vid} — {meta['title']} ({when})"


def main() -> int:
    cfg = {**DEFAULTS, **pipeline.load_cfg().get("kids_trend", {})}
    dry_run = os.environ.get("UPLOAD_YOUTUBE") == "0"
    if not dry_run:
        upload_youtube.check_auth(cfg["token_env"])  # gagal cepat sebelum membuang kuota AI

    try:
        ranked = rank_themes(popular_kids_videos(cfg["search_queries"]))
        print("Tema teratas:", ", ".join(ranked[:5]))
    except Exception as e:  # noqa: BLE001 - pesan error requests memuat API key, jadi hanya jenisnya dicetak
        print(f"⚠️ Data tren tidak terbaca ({type(e).__name__}). Tema dipilih acak.")
        ranked = rank_themes([])

    try:
        used = used_ids()
    except Exception:  # noqa: BLE001
        if not dry_run:
            raise  # tanpa riwayat bisa terjadi upload ganda
        used = []

    results = []
    for n in range(1 if dry_run else int(cfg["videos_per_run"])):
        picked = pick_topic(ranked, used)
        if not picked:
            results.append("[kids] ERROR: semua kombinasi tema sudah dipakai. Tambah THEMES/LESSONS.")
            break
        tid, theme, lesson = picked
        used.insert(0, tid)
        print(f"\n🧸 Video {n + 1}: tema '{theme}', pesan '{lesson}'")
        try:
            results.append(produce(tid, theme, lesson, cfg, os.path.join(pipeline.OUT_DIR, f"kids{n + 1}"), dry_run))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            results.append(f"[kids] ERROR: {type(e).__name__}: {str(e)[:200]}")

    pipeline.write_report(results)
    pipeline.write_summary("Hasil run kids_trend" + (" (dry-run)" if dry_run else ""), results)
    done = [r for r in results if "youtube.com/watch" in r]
    if done:
        notify.notify(f"Shorts-ai kids: {len(done)} video terupload", results)
    return 1 if any("ERROR" in r for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())

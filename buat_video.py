import os
import json
import time
import math
import wave
import struct
import textwrap
import asyncio
import requests
import numpy as np
import PIL.Image
import PIL.ImageDraw
import PIL.ImageFont
import edge_tts
from google import genai
from google.genai import types
from moviepy.editor import (
    AudioFileClip,
    ImageClip,
    VideoClip,
    CompositeAudioClip,
    concatenate_videoclips,
)

# 1. Ambil topik dari input GitHub
topik = os.environ.get("TOPIK_VIDEO", "Perusahaan Big Four di Indonesia")
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

def panggil_gemini_json(isi_prompt):
    daftar_model = ["gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash-lite"]
    for _ in range(4):
        for nama_model in daftar_model:
            try:
                res = client.models.generate_content(
                    model=nama_model,
                    contents=isi_prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                    ),
                )
                teks = res.text.strip()
                if teks.startswith("```"):
                    teks = teks.split("\n", 1)[1].rsplit("```", 1)[0].strip()
                return json.loads(teks)
            except Exception as e:
                print(f"Model {nama_model} sibuk ({e}), mencoba ulang dalam 5 detik...")
                time.sleep(5)
    raise RuntimeError("Server AI sedang penuh. Silakan coba jalankan ulang beberapa menit lagi.")

# 2. Susun struktur bab & potongan visual cepat (tiap 2-3 detik ganti gambar)
prompt = f"""
Buatkan struktur video YouTube explainer bergaya cepat dan minimalis (latar putih, teks hitam tegas, ganti gambar tiap 2-3 detik) tentang: {topik}.

Bagi pembahasan menjadi 4 sampai 6 topik utama (misalnya jika Big Four maka 4 perusahaan; jika ideologi/konsep maka 5-6 poin utama).
Untuk SETIAP topik utama, buat 6 sampai 8 slide pendek (micro-slides) berurutan yang mencakup: Definisi/Profil, Sejarah Singkat, 2 Kelebihan, 2 Kekurangan, dan Contoh.

Aturan tata_letak:
- Gunakan "center" untuk slide Definisi, Sejarah Singkat, dan Contoh (teks_layar cukup 2-4 kata kunci singkat di bawah gambar).
- Gunakan "split" untuk slide Kelebihan dan Kekurangan (teks_layar berisi 1 kalimat poin ringkas yang tampil di sisi kiri layar).

Kembalikan HANYA JSON array of objects dengan format persis berikut:
[
  {{
    "judul_topik": "Nama Topik (contoh: Kapitalisme atau PwC Indonesia)",
    "label_bulatan": "LABEL KAPITAL SINGKAT (maks 14 huruf, contoh: KAPITALISME)",
    "kata_kunci_bulatan": "2 kata bahasa Inggris untuk ikon bulatan topik ini",
    "slides": [
      {{
        "sub_judul": "Definisi",
        "tata_letak": "center",
        "teks_layar": "Sistem Ekonomi",
        "narasi": "1 kalimat pendek bahasa Indonesia siap baca tanpa simbol/emoji (8-14 kata).",
        "kata_kunci_gambar": "2 kata kunci bahasa Inggris spesifik untuk gambar slide ini"
      }}
    ]
  }}
]
"""

data_topik = panggil_gemini_json(prompt)
print(f"Berhasil menyusun {len(data_topik)} topik utama!")

# 3. Buat efek suara transisi singkat (pop.wav) saat zoom ke bulatan baru
def buat_efek_pop(nama_file="pop.wav"):
    sample_rate = 44100
    durasi = 0.15
    jumlah_sample = int(sample_rate * durasi)
    with wave.open(nama_file, "w") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        for i in range(jumlah_sample):
            t = i / sample_rate
            freq = 360 + (720 * (t / durasi))
            amp = math.sin(math.pi * (t / durasi)) * 0.45
            nilai = int(amp * 32767.0 * math.sin(2.0 * math.pi * freq * t))
            wav_file.writeframes(struct.pack("<h", nilai))

buat_efek_pop()

# 4. Muat font bersih (Bold & Regular)
def muat_font(ukuran, tebal=True):
    kandidat = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if tebal else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in kandidat:
        if os.path.exists(path):
            return PIL.ImageFont.truetype(path, ukuran)
    return PIL.ImageFont.load_default()

font_judul_besar = muat_font(44, tebal=True)
font_sub_judul = muat_font(30, tebal=True)
font_caption_bawah = muat_font(32, tebal=True)
font_poin_kiri = muat_font(25, tebal=False)
font_label_bulatan = muat_font(20, tebal=True)

# 5. Pengunduh gambar dari Pixabay dengan sistem cache agar cepat & bervariasi
api_key_pixabay = os.environ["PIXABAY_API_KEY"]
cache_pixabay = {}
url_sudah_dipakai = set()
counter_img = 0

def ambil_gambar(kata_kunci):
    global counter_img
    kunci = kata_kunci.lower().strip()
    if kunci not in cache_pixabay:
        q = requests.utils.quote(kunci)
        url = f"https://pixabay.com/api/?key={api_key_pixabay}&q={q}&per_page=10"
        try:
            res = requests.get(url, timeout=15).json()
            cache_pixabay[kunci] = res.get("hits", [])
        except Exception:
            cache_pixabay[kunci] = []

    hits = cache_pixabay[kunci]
    if not hits:
        if "_fallback_" not in cache_pixabay:
            res = requests.get(f"https://pixabay.com/api/?key={api_key_pixabay}&q=business+finance+idea&per_page=20", timeout=15).json()
            cache_pixabay["_fallback_"] = res.get("hits", [])
        hits = cache_pixabay["_fallback_"]

    pilihan_url = None
    for hit in hits:
        u = hit.get("webformatURL") or hit.get("largeImageURL")
        if u and u not in url_sudah_dipakai:
            pilihan_url = u
            url_sudah_dipakai.add(u)
            break

    if not pilihan_url and hits:
        pilihan_url = hits[counter_img % len(hits)].get("webformatURL")

    counter_img += 1
    nama_file = f"aset_{counter_img}.jpg"
    if pilihan_url:
        try:
            r = requests.get(pilihan_url, timeout=15)
            with open(nama_file, "wb") as f:
                f.write(r.content)
            return PIL.Image.open(nama_file).convert("RGB")
        except Exception:
            pass

    # Cadangan kotak abu-abu terang jika koneksi gagal
    img_kosong = PIL.Image.new("RGB", (600, 400), (235, 238, 242))
    return img_kosong

# Helper menyesuaikan ukuran gambar secara proporsional tanpa gepeng
def muat_gambar_proporsional(img, max_w, max_h):
    w, h = img.size
    rasio = min(max_w / max(w, 1), max_h / max(h, 1))
    baru_w = max(1, int(w * rasio))
    baru_h = max(1, int(h * rasio))
    return img.resize((baru_w, baru_h), PIL.Image.LANCZOS)

# 6. Bangun layar "Menu Peta Bulat-Bulat" (Overview Grid)
jumlah_topik = len(data_topik)
kolom = jumlah_topik if jumlah_topik <= 4 else math.ceil(jumlah_topik / 2)
baris = 1 if jumlah_topik <= 4 else 2
radius = 105 if baris == 1 else 88

kanvas_peta = PIL.Image.new("RGB", (1280, 720), (255, 255, 255))
draw_peta = PIL.ImageDraw.Draw(kanvas_peta)
koordinat_bulatan = []

jarak_x = 1140 // max(kolom, 1)
start_y = 330 if baris == 1 else 210
jarak_y = 310

for idx, item in enumerate(data_topik):
    r_idx = idx // kolom
    c_idx = idx % kolom
    jumlah_di_baris = kolom if (r_idx == 0 and baris == 2) else (jumlah_topik - r_idx * kolom)
    offset_x = (1280 - (jumlah_di_baris * jarak_x)) // 2 + (jarak_x // 2)

    cx = offset_x + c_idx * jarak_x
    cy = start_y + r_idx * jarak_y
    koordinat_bulatan.append((cx, cy))

    # Ambil & potong gambar menjadi lingkaran sempurna
    img_bulat = ambil_gambar(item.get("kata_kunci_bulatan", item["judul_topik"]))
    sisi = min(img_bulat.size)
    left = (img_bulat.width - sisi) // 2
    top = (img_bulat.height - sisi) // 2
    img_persegi = img_bulat.crop((left, top, left + sisi, top + sisi)).resize((radius * 2, radius * 2), PIL.Image.LANCZOS)

    mask = PIL.Image.new("L", (radius * 2, radius * 2), 0)
    PIL.ImageDraw.Draw(mask).ellipse((0, 0, radius * 2, radius * 2), fill=255)
    kanvas_peta.paste(img_persegi, (cx - radius, cy - radius), mask)

    # Bingkai lingkaran hitam tebal
    draw_peta.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(15, 15, 15), width=5)

    # Label huruf kapital tebal di bawah lingkaran
    label = item.get("label_bulatan", item["judul_topik"]).upper()
    bbox = draw_peta.textbbox((0, 0), label, font=font_label_bulatan)
    lw = bbox[2] - bbox[0]
    draw_peta.text((cx - lw // 2, cy + radius + 16), label, font=font_label_bulatan, fill=(15, 15, 15))

# 7. Fungsi pembuat slide latar putih bersih (Tata letak Center & Split)
def buat_gambar_slide(judul_topik, sub_judul, tata_letak, teks_layar, img_aset):
    kanvas = PIL.Image.new("RGB", (1280, 720), (255, 255, 255))
    draw = PIL.ImageDraw.Draw(kanvas)

    # Judul utama di bagian atas tengah
    bbox_j = draw.textbbox((0, 0), judul_topik, font=font_judul_besar)
    jw = bbox_j[2] - bbox_j[0]
    draw.text(((1280 - jw) // 2, 42), judul_topik, font=font_judul_besar, fill=(15, 15, 15))

    if tata_letak == "split":
        # Layout Kiri-Kanan (untuk Kelebihan & Kekurangan)
        draw.text((100, 235), sub_judul, font=font_sub_judul, fill=(15, 15, 15))

        baris_teks = textwrap.wrap(teks_layar, width=32)
        y_teks = 285
        for baris_str in baris_teks[:5]:
            draw.text((100, y_teks), baris_str, font=font_poin_kiri, fill=(45, 45, 45))
            y_teks += 36

        img_fit = muat_gambar_proporsional(img_aset, 540, 410)
        ix = 640 + (540 - img_fit.width) // 2
        iy = 165 + (410 - img_fit.height) // 2
        kanvas.paste(img_fit, (ix, iy))
    else:
        # Layout Tengah (untuk Definisi, Sejarah Singkat, Contoh)
        bbox_s = draw.textbbox((0, 0), sub_judul, font=font_sub_judul)
        sw = bbox_s[2] - bbox_s[0]
        draw.text(((1280 - sw) // 2, 106), sub_judul, font=font_sub_judul, fill=(30, 30, 30))

        img_fit = muat_gambar_proporsional(img_aset, 620, 390)
        ix = (1280 - img_fit.width) // 2
        iy = 165 + (390 - img_fit.height) // 2
        kanvas.paste(img_fit, (ix, iy))

        if teks_layar:
            bbox_c = draw.textbbox((0, 0), teks_layar, font=font_caption_bawah)
            cw = bbox_c[2] - bbox_c[0]
            draw.text(((1280 - cw) // 2, 585), teks_layar, font=font_caption_bawah, fill=(15, 15, 15))

    return np.array(kanvas)

# 8. Rakit semua klip (Zoom-in Bulatan -> Slide Cepat berurutan)
semua_klip = []
idx_audio = 0

for idx_topik, topik_obj in enumerate(data_topik):
    judul_topik = topik_obj["judul_topik"]
    target_cx, target_cy = koordinat_bulatan[idx_topik]

    # Klip Animasi Zoom-In ke dalam bulatan topik (1.3 detik)
    dur_zoom = 1.3
    def frame_zoom(t, cx=target_cx, cy=target_cy):
        progres = (t / dur_zoom) ** 1.6
        skala = 1.0 + 3.0 * progres
        vw = 1280.0 / skala
        vh = 720.0 / skala
        geser = min(1.0, progres * 1.35)
        cur_x = 640.0 + (cx - 640.0) * geser
        cur_y = 360.0 + (cy - 360.0) * geser

        x1 = max(0, min(1280 - vw, cur_x - vw / 2.0))
        y1 = max(0, min(720 - vh, cur_y - vh / 2.0))
        crop = kanvas_peta.crop((int(x1), int(y1), int(x1 + vw), int(y1 + vh)))
        return np.array(crop.resize((1280, 720), PIL.Image.BILINEAR))

    suara_pop = AudioFileClip("pop.wav").volumex(0.4).set_duration(0.15)
    klip_zoom = VideoClip(frame_zoom, duration=dur_zoom).set_audio(suara_pop)
    semua_klip.append(klip_zoom)

    # Rakit setiap micro-slide cepat di dalam topik tersebut
    for slide in topik_obj.get("slides", []):
        narasi = slide.get("narasi", "").strip()
        if not narasi:
            continue

        idx_audio += 1
        file_mp3 = f"narasi_{idx_audio}.mp3"
        async def buat_tts():
            comm = edge_tts.Communicate(narasi, "id-ID-ArdiNeural", rate="+18%")
            await comm.save(file_mp3)
        asyncio.run(buat_tts())

        klip_suara = AudioFileClip(file_mp3)
        img_slide_aset = ambil_gambar(slide.get("kata_kunci_gambar", judul_topik))
        arr_frame = buat_gambar_slide(
            judul_topik=judul_topik,
            sub_judul=slide.get("sub_judul", ""),
            tata_letak=slide.get("tata_letak", "center"),
            teks_layar=slide.get("teks_layar", ""),
            img_aset=img_slide_aset,
        )

        klip_slide = ImageClip(arr_frame).set_duration(klip_suara.duration).set_audio(klip_suara)
        semua_klip.append(klip_slide)

    print(f"Topik {idx_topik + 1}/{jumlah_topik} selesai dirakit: {judul_topik}")

# 9. Render hasil akhir MP4
video_final = concatenate_videoclips(semua_klip, method="compose")
video_final.write_videofile("hasil_video.mp4", fps=24, codec="libx264", audio_codec="aac")
print("Video explainer selesai dirender!")

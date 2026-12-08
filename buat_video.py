import os
import json
import time
import math
import wave
import struct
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
    VideoClip,
    CompositeAudioClip,
    concatenate_videoclips,
)

# 1. Ambil topik dari input GitHub
topik = os.environ.get("TOPIK_VIDEO", "Perusahaan Big Four di Indonesia")
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

# Fungsi panggil Gemini dengan auto-retry & fallback jika server sibuk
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
    raise RuntimeError("Server AI sedang sangat penuh. Coba jalankan ulang beberapa menit lagi.")

# 2. Buat naskah terstruktur per adegan ala "Semua Penjelasan Dalam 10 Menit!"
prompt = f"""
Buatkan naskah video YouTube edukasi bergaya cepat, padat, dan interaktif (seperti format 'Semua Penjelasan ... Dalam 10 Menit!') tentang: {topik}.

Pecah naskah menjadi 14 sampai 18 adegan pendek (scenes).
Untuk setiap poin/subtopik utama (misalnya tiap perusahaan atau tiap ideologi), jelaskan secara runtut: definisi/profil singkat, sejarah/tokoh/afiliasi, kelebihan, kekurangan, dan contohnya.

Kembalikan HANYA dalam format JSON array of objects dengan struktur persis seperti ini:
[
  {{
    "bab": "Judul Singkat Segmen (maks 3 kata, contoh: 1. PwC Indonesia)",
    "narasi": "1 sampai 2 kalimat narasi bahasa Indonesia yang santai, tegas, enak didengar, tanpa simbol atau emoji (15-25 kata).",
    "kata_kunci_gambar": "2 kata kunci bahasa Inggris spesifik untuk ilustrasi adegan ini (contoh: corporate skyscraper audit)"
  }}
]
"""

adegan_list = panggil_gemini_json(prompt)
print(f"Berhasil menyusun {len(adegan_list)} adegan interaktif!")

# 3. Buat efek suara transisi singkat (pop.wav) saat berganti bab
def buat_efek_transisi(nama_file="pop.wav"):
    sample_rate = 44100
    durasi = 0.16
    jumlah_sample = int(sample_rate * durasi)
    with wave.open(nama_file, "w") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        for i in range(jumlah_sample):
            t = i / sample_rate
            freq = 320 + (680 * (t / durasi))
            amp = math.sin(math.pi * (t / durasi)) * 0.4
            nilai = int(amp * 32767.0 * math.sin(2.0 * math.pi * freq * t))
            wav_file.writeframes(struct.pack("<h", nilai))

buat_efek_transisi()

# 4. Siapkan font teks (judul bab & subtitle)
def muat_font(ukuran, tebal=True):
    kandidat = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if tebal else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in kandidat:
        if os.path.exists(path):
            return PIL.ImageFont.truetype(path, ukuran)
    return PIL.ImageFont.load_default()

font_bab = muat_font(26, tebal=True)
font_sub = muat_font(32, tebal=True)

# 5. Fungsi unduh gambar unik per adegan dari Pixabay
api_key_pixabay = os.environ["PIXABAY_API_KEY"]
url_terpakai = set()

def ambil_gambar_adegan(kata_kunci, indeks):
    query = requests.utils.quote(kata_kunci)
    url = f"https://pixabay.com/api/?key={api_key_pixabay}&q={query}&orientation=horizontal&per_page=8"
    res = requests.get(url).json()
    hits = res.get("hits", [])

    if not hits:
        fallback = requests.utils.quote("modern business technology abstract")
        res = requests.get(f"https://pixabay.com/api/?key={api_key_pixabay}&q={fallback}&orientation=horizontal&per_page=15").json()
        hits = res.get("hits", [])

    pilihan_url = None
    for hit in hits:
        img_url = hit.get("largeImageURL") or hit.get("webformatURL")
        if img_url and img_url not in url_terpakai:
            pilihan_url = img_url
            url_terpakai.add(img_url)
            break

    if not pilihan_url and hits:
        pilihan_url = hits[indeks % len(hits)].get("largeImageURL")

    nama_img = f"img_{indeks}.jpg"
    if pilihan_url:
        with open(nama_img, "wb") as f:
            f.write(requests.get(pilihan_url).content)
        img = PIL.Image.open(nama_img).convert("RGB")
    else:
        img = PIL.Image.new("RGB", (1440, 810), color=(25, 35, 55))

    return img.resize((1440, 810), PIL.Image.LANCZOS)

# Helper memecah kalimat narasi menjadi potongan subtitle 5-6 kata
def pecah_subtitle(teks, maks_kata=6):
    kata = teks.split()
    potongan = []
    for i in range(0, len(kata), maks_kata):
        potongan.append(" ".join(kata[i : i + maks_kata]))
    return potongan if potongan else [teks]

# 6. Bangun klip video dinamis untuk setiap adegan
klip_adegan = []
bab_sebelumnya = ""
total_adegan = len(adegan_list)

for i, item in enumerate(adegan_list):
    bab = item.get("bab", f"Bagian {i+1}").strip()
    narasi = item.get("narasi", "").strip()
    kw = item.get("kata_kunci_gambar", "business office").strip()

    # Buat suara narator dengan tempo +15% agar energik
    file_suara = f"suara_{i}.mp3"
    async def gen_tts():
        comm = edge_tts.Communicate(narasi, "id-ID-ArdiNeural", rate="+15%")
        await comm.save(file_suara)
    asyncio.run(gen_tts())

    suara_clip = AudioFileClip(file_suara)
    durasi = suara_clip.duration

    # Tambahkan bunyi transisi jika pindah bab
    if i > 0 and bab.lower() != bab_sebelumnya.lower():
        pop_clip = AudioFileClip("pop.wav").volumex(0.35).set_duration(min(0.16, durasi))
        audio_final_adegan = CompositeAudioClip([suara_clip, pop_clip]).set_duration(durasi)
    else:
        audio_final_adegan = suara_clip

    bab_sebelumnya = bab

    # Siapkan gambar & daftar potongan subtitle
    gambar_dasar = ambil_gambar_adegan(kw, i)
    daftar_sub = pecah_subtitle(narasi, maks_kata=6)

    def buat_frame(t, img=gambar_dasar, judul_bab=bab, subs=daftar_sub, dur=durasi, idx_scene=i):
        # Efek zoom-in perlahan (Ken Burns effect)
        rasio = t / max(dur, 0.01)
        skala = 1.0 + (0.11 * rasio)
        lebar_crop = int(1440 / skala)
        tinggi_crop = int(810 / skala)
        x1 = (1440 - lebar_crop) // 2
        y1 = (810 - tinggi_crop) // 2

        frame = img.crop((x1, y1, x1 + lebar_crop, y1 + tinggi_crop)).resize((1280, 720), PIL.Image.BILINEAR)
        frame = frame.convert("RGBA")

        overlay = PIL.Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
        draw = PIL.ImageDraw.Draw(overlay)

        # Gelapkan sedikit keseluruhan layar agar teks kontras
        draw.rectangle([0, 0, 1280, 720], fill=(10, 15, 25, 75))

        # Progress bar di bagian paling atas layar
        progres_total = (idx_scene + rasio) / total_adegan
        draw.rectangle([0, 0, 1280, 8], fill=(255, 255, 255, 60))
        draw.rectangle([0, 0, int(1280 * progres_total), 8], fill=(239, 68, 68, 255))

        # Kartu Judul Bab di pojok kiri atas
        bbox_bab = draw.textbbox((0, 0), judul_bab, font=font_bab)
        w_bab = bbox_bab[2] - bbox_bab[0]
        draw.rounded_rectangle([40, 32, 40 + w_bab + 44, 84], radius=12, fill=(220, 38, 38, 235))
        draw.text((62, 43), judul_bab, font=font_bab, fill=(255, 255, 255, 255))

        # Pilih potongan subtitle yang aktif saat detik ke-t
        idx_sub = min(int(rasio * len(subs)), len(subs) - 1)
        teks_sub = subs[idx_sub]

        bbox_sub = draw.textbbox((0, 0), teks_sub, font=font_sub)
        w_sub = bbox_sub[2] - bbox_sub[0]
        h_sub = bbox_sub[3] - bbox_sub[1]
        pos_x = (1280 - w_sub) // 2
        pos_y = 605

        draw.rounded_rectangle(
            [pos_x - 28, pos_y - 16, pos_x + w_sub + 28, pos_y + h_sub + 20],
            radius=14,
            fill=(15, 23, 42, 220),
        )
        draw.text((pos_x, pos_y), teks_sub, font=font_sub, fill=(255, 255, 255, 255))

        hasil = PIL.Image.alpha_composite(frame, overlay).convert("RGB")
        return np.array(hasil)

    klip = VideoClip(buat_frame, duration=durasi).set_audio(audio_final_adegan)
    klip_adegan.append(klip)
    print(f"Adegan {i+1}/{total_adegan} selesai dirakit ({bab})")

# 7. Gabungkan semua adegan menjadi satu video utuh
video_final = concatenate_videoclips(klip_adegan, method="compose")
video_final.write_videofile("hasil_video.mp4", fps=24, codec="libx264", audio_codec="aac")
print("Video interaktif selesai dirender!")

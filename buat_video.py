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
    VideoClip,
    CompositeAudioClip,
    concatenate_videoclips,
)

# Resolusi Vertikal 9:16 (Reels / TikTok / YouTube Shorts)
W, H = 720, 1280

# 1. Ambil topik dari input GitHub
topik = os.environ.get("TOPIK_VIDEO", "Perusahaan Big Four di Indonesia")
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

def dapatkan_daftar_model():
    prioritas = ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3-flash", "gemini-2.5-pro"]
    tersedia = []
    try:
        for m in client.models.list():
            nama = m.name.replace("models/", "")
            aksi = getattr(m, "supported_actions", None) or []
            if "gemini" in nama and (not aksi or "generateContent" in aksi):
                if not any(x in nama for x in ["embedding", "imagen", "veo", "aqa", "tts"]):
                    tersedia.append(nama)
    except Exception:
        pass
    urut = [m for m in prioritas if m in tersedia] + [m for m in tersedia if m not in prioritas]
    return urut if urut else ["gemini-3.5-flash-lite"]

def panggil_gemini_json(isi_prompt):
    daftar_model = dapatkan_daftar_model()
    for putaran in range(8):
        for nama_model in list(daftar_model):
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
                pesan = str(e)
                if "404" in pesan or "NOT_FOUND" in pesan:
                    if nama_model in daftar_model:
                        daftar_model.remove(nama_model)
                else:
                    print(f"Server AI ({nama_model}) sibuk, menunggu 12 detik ({putaran + 1}/8)...")
                    time.sleep(12)
    raise RuntimeError("Server AI sedang penuh. Coba jalankan ulang beberapa menit lagi.")

# 2. Susun naskah bergaya obrolan Reels/TikTok yang natural & dinamis
prompt = f"""
Buatkan naskah dan struktur visual video vertikal Reels/TikTok explainer bergaya cepat dan interaktif tentang: {topik}.

Bagi pembahasan menjadi 4 topik utama (contoh: jika Big Four maka 4 perusahaan; jika konsep/ideologi maka 4 poin utama).
Untuk SETIAP topik utama, buat 5 sampai 6 slide cepat berurutan yang mencakup: Definisi/Profil, Sejarah/Afiliasi, Kelebihan, Kekurangan, dan Contoh.

Aturan PENTING agar suara narator terdengar seperti manusia bercerita (bukan robot):
- Gunakan gaya bahasa lisan Indonesia yang santai, ekspresif, dan mengalir seperti kreator edukasi TikTok/Reels.
- Sisipkan kata sambung lisan alami di awal kalimat seperti: "Nah,", "Ternyata,", "Uniknya,", "Jadi gini,", "Sayangnya,", "Contohnya,".
- Gunakan tanda koma (,) untuk jeda napas pendek agar intonasi narator hidup. Jangan pakai simbol aneh atau emoji.

Kembalikan HANYA JSON array of objects dengan format persis ini:
[
  {{
    "judul_topik": "Nama Topik (contoh: PwC Indonesia)",
    "label_bulatan": "LABEL SINGKAT (maks 12 huruf kapital, contoh: PWC)",
    "kata_kunci_bulatan": "2 kata bahasa Inggris untuk ikon bulatan",
    "slides": [
      {{
        "sub_judul": "DEFINISI",
        "teks_sorotan": "2-4 kata kunci utama di layar",
        "narasi": "1 kalimat bahasa Indonesia gaya bercerita santai dengan tanda baca alami (10-16 kata).",
        "kata_kunci_gambar": "2 kata bahasa Inggris spesifik untuk ilustrasi slide ini"
      }}
    ]
  }}
]
"""

data_topik = panggil_gemini_json(prompt)
print(f"Berhasil menyusun {len(data_topik)} topik utama!")

# 3. Unduh Font Modern (Poppins ExtraBold & SemiBold) agar tampilan jauh lebih rapi
def siapkan_font():
    urls = {
        "Poppins-ExtraBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-ExtraBold.ttf",
        "Poppins-SemiBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-SemiBold.ttf",
    }
    for nama, url in urls.items():
        if not os.path.exists(nama):
            try:
                r = requests.get(url, timeout=15)
                if r.status_code == 200 and len(r.content) > 10000:
                    with open(nama, "wb") as f:
                        f.write(r.content)
            except Exception:
                pass

siapkan_font()

def muat_font(ukuran, tebal=True):
    pilihan = (
        ["Poppins-ExtraBold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if tebal
        else ["Poppins-SemiBold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for path in pilihan:
        if os.path.exists(path):
            return PIL.ImageFont.truetype(path, ukuran)
    return PIL.ImageFont.load_default()

font_header_peta = muat_font(40, tebal=True)
font_judul_topik = muat_font(42, tebal=True)
font_badge = muat_font(22, tebal=True)
font_sorotan = muat_font(30, tebal=True)
font_subtitle = muat_font(26, tebal=False)
font_label_bulat = muat_font(20, tebal=True)

# 4. Generator Efek Suara Pop & Musik Latar Ambient Halus
def buat_efek_pop(nama_file="pop.wav"):
    sr = 44100
    dur = 0.14
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    freq = 380 + 750 * (t / dur)
    env = np.sin(np.pi * (t / dur)) * 0.42
    wave_data = (env * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16)
    with wave.open(nama_file, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(wave_data.tobytes())

def buat_backsound_halus(durasi_detik, nama_file="bgm.wav"):
    sr = 44100
    total_samples = int(sr * (durasi_detik + 1.0))
    t = np.linspace(0, durasi_detik + 1.0, total_samples, endpoint=False)
    # Progresi akor ambient lembut (Cmaj7 - Am7 - Fmaj7 - G6)
    akor_list = [
        [261.63, 329.63, 392.00, 493.88],
        [220.00, 261.63, 329.63, 392.00],
        [174.61, 220.00, 261.63, 329.63],
        [196.00, 246.94, 293.66, 329.63],
    ]
    sinyal = np.zeros(total_samples, dtype=np.float32)
    dur_ketuk = 2.0
    for i in range(int(math.ceil((durasi_detik + 1.0) / dur_ketuk))):
        mulai = int(i * dur_ketuk * sr)
        akhir = min(total_samples, int((i + 1) * dur_ketuk * sr))
        seg_t = np.linspace(0, (akhir - mulai) / sr, akhir - mulai, endpoint=False)
        env = np.minimum(1.0, seg_t / 0.15) * np.exp(-1.1 * seg_t)
        nada = akor_list[i % len(akor_list)]
        campuran = sum(np.sin(2 * np.pi * f * seg_t) for f in nada) / len(nada)
        sinyal[mulai:akhir] += (campuran * env * 0.065).astype(np.float32)

    pcm = np.clip(sinyal * 32767, -32767, 32767).astype(np.int16)
    with wave.open(nama_file, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

buat_efek_pop()

# 5. Fungsi Suara Narator Natural (GadisNeural + intonasi santai)
def buat_suara_aman(teks, nama_file):
    for _ in range(3):
        try:
            async def _run():
                comm = edge_tts.Communicate(
                    teks,
                    "id-ID-GadisNeural",
                    rate="+8%",
                    pitch="+2Hz",
                )
                await comm.save(nama_file)
            asyncio.run(_run())
            if os.path.exists(nama_file) and os.path.getsize(nama_file) > 0:
                return
        except Exception:
            time.sleep(2)
    raise RuntimeError(f"Gagal membuat suara: {teks}")

# 6. Pengunduh Gambar Pixabay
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
            cache_pixabay[kunci] = requests.get(url, timeout=15).json().get("hits", [])
        except Exception:
            cache_pixabay[kunci] = []

    hits = cache_pixabay[kunci]
    if not hits:
        if "_fallback_" not in cache_pixabay:
            res = requests.get(f"https://pixabay.com/api/?key={api_key_pixabay}&q=modern+minimalist+business&per_page=20", timeout=15).json()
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

    return PIL.Image.new("RGB", (600, 600), (235, 238, 245))

def potong_persegi_dan_sudut(img, ukuran, radius_sudut=28):
    w, h = img.size
    sisi = min(w, h)
    left = (w - sisi) // 2
    top = (h - sisi) // 2
    persegi = img.crop((left, top, left + sisi, top + sisi)).resize((ukuran, ukuran), PIL.Image.LANCZOS)
    mask = PIL.Image.new("L", (ukuran, ukuran), 0)
    PIL.ImageDraw.Draw(mask).rounded_rectangle((0, 0, ukuran, ukuran), radius=radius_sudut, fill=255)
    hasil = PIL.Image.new("RGBA", (ukuran, ukuran), (0, 0, 0, 0))
    hasil.paste(persegi, (0, 0), mask)
    return hasil

# 7. Bangun Layar Menu "Bulet-Bulet" Vertikal (Grid 2 Kolom)
jumlah_topik = len(data_topik)
kolom = 2
baris = math.ceil(jumlah_topik / kolom)
radius = 108

kanvas_peta = PIL.Image.new("RGB", (W, H), (250, 250, 252))
draw_peta

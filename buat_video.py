import os, json, time, math, wave, textwrap, asyncio, requests
import numpy as np
import PIL.Image, PIL.ImageDraw, PIL.ImageFont
import edge_tts
from google import genai
from google.genai import types
from moviepy.editor import AudioFileClip, VideoClip, CompositeAudioClip, concatenate_videoclips

if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

W, H = 720, 1280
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
                    config=types.GenerateContentConfig(response_mime_type="application/json"),
                )
                teks = res.text.strip()
                if teks.startswith("```"):
                    teks = teks.split("\n", 1)[1].rsplit("```", 1)[0].strip()
                return json.loads(teks)
            except Exception as e:
                if "404" in str(e) or "NOT_FOUND" in str(e):
                    if nama_model in daftar_model:
                        daftar_model.remove(nama_model)
                else:
                    print(f"Server AI ({nama_model}) sibuk, tunggu 10 detik ({putaran + 1}/8)...")
                    time.sleep(10)
    raise RuntimeError("Server AI penuh. Silakan jalankan ulang beberapa menit lagi.")

prompt = f"""
Buatkan naskah dan struktur visual video vertikal Reels/TikTok explainer bergaya cepat tentang: {topik}.
Bagi pembahasan menjadi 4 topik utama. Untuk SETIAP topik, buat 5 slide cepat berurutan: Definisi/Profil, Sejarah/Afiliasi, Kelebihan, Kekurangan, dan Contoh.
Gunakan bahasa lisan Indonesia santai seperti kreator TikTok (sisipkan kata "Nah,", "Ternyata,", "Uniknya,", "Sayangnya,", "Contohnya," dan tanda koma agar intonasi hidup). Tanpa simbol/emoji.

Kembalikan HANYA JSON array:
[
  {{
    "judul_topik": "Nama Topik (contoh: PwC Indonesia)",
    "label_bulatan": "LABEL KAPITAL (maks 12 huruf)",
    "kata_kunci_bulatan": "2 kata Inggris ikon bulatan",
    "slides": [
      {{
        "sub_judul": "DEFINISI",
        "teks_sorotan": "2-4 kata kunci layar",
        "narasi": "1 kalimat bahasa Indonesia santai siap baca (10-16 kata).",
        "kata_kunci_gambar": "2 kata Inggris ilustrasi"
      }}
    ]
  }}
]
"""

data_topik = panggil_gemini_json(prompt)
print(f"Berhasil menyusun {len(data_topik)} topik utama!")

# Unduh Font Modern Poppins
for nama, url in {
    "Poppins-ExtraBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-ExtraBold.ttf",
    "Poppins-SemiBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-SemiBold.ttf",
}.items():
    if not os.path.exists(nama):
        try:
            r = requests.get(url, timeout=15)
            if r.status_code == 200 and len(r.content) > 10000:
                open(nama, "wb").write(r.content)
        except Exception:
            pass

def muat_font(ukuran, tebal=True):
    jalur = ["Poppins-ExtraBold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"] if tebal else [
        "Poppins-SemiBold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]
    for p in jalur:
        if os.path.exists(p):
            return PIL.ImageFont.truetype(p, ukuran)
    return PIL.ImageFont.load_default()

f_header = muat_font(40, True)
f_judul = muat_font(42, True)
f_badge = muat_font(22, True)
f_sorot = muat_font(30, True)
f_sub = muat_font(26, False)
f_bulat = muat_font(20, True)

# Generator Efek Pop & Backsound Ambient Halus
def simpan_wav(nama, data_float, sr=44100):
    pcm = np.clip(data_float * 32767, -32767, 32767).astype(np.int16)
    with wave.open(nama, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

t_pop = np.linspace(0, 0.14, int(44100 * 0.14), endpoint=False)
simpan_wav("pop.wav", np.sin(np.pi * (t_pop / 0.14)) * 0.42 * np.sin(2 * np.pi * (380 + 750 * (t_pop / 0.14)) * t_pop))

def buat_backsound(durasi, nama="bgm.wav"):
    sr = 44100
    n_tot = int(sr * (durasi + 1.0))
    akor = [[261.63, 329.63, 392.0, 493.88], [220.0, 261.63, 329.63, 392.0], [174.61, 220.0, 261.63, 329.63], [196.0, 246.94, 293.66, 329.63]]
    sinyal = np.zeros(n_tot, dtype=np.float32)
    for i in range(int(math.ceil((durasi + 1.0) / 2.0))):
        a, b = int(i * 2.0 * sr), min(n_tot, int((i + 1) * 2.0 * sr))
        st = np.linspace(0, (b - a) / sr, b - a, endpoint=False)
        env = np.minimum(1.0, st / 0.15) * np.exp(-1.1 * st)
        sinyal[a:b] += (sum(np.sin(2 * np.pi * f * st) for f in akor[i % 4]) / 4.0 * env * 0.065).astype(np.float32)
    simpan_wav(nama, sinyal, sr)

def buat_suara_aman(teks, nama_file):
    for _ in range(3):
        try:
            async def _run():
                await edge_tts.Communicate(teks, "id-ID-GadisNeural", rate="+8%", pitch="+2Hz").save(nama_file)
            asyncio.run(_run())
            if os.path.exists(nama_file) and os.path.getsize(nama_file) > 0:
                return
        except Exception:
            time.sleep(2)
    raise RuntimeError(f"Gagal TTS: {teks}")

api_key_pixabay = os.environ["PIXABAY_API_KEY"]
cache_px, terpakai, hitung_img = {}, set(), 0

def ambil_gambar(kata_kunci):
    global hitung_img
    k = kata_kunci.lower().strip()
    if k

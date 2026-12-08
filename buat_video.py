import os, json, time, math, wave, textwrap, asyncio, requests
import numpy as np
import PIL.Image, PIL.ImageDraw, PIL.ImageFont
import edge_tts
from google import genai
from google.genai import types
from moviepy.editor import (
    AudioFileClip, VideoClip, CompositeAudioClip, concatenate_videoclips
)

if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

W, H = 720, 1280
topik = os.environ.get("TOPIK_VIDEO", "Perusahaan Big Four di Indonesia")
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

def list_model_aktif():
    prio = ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3-flash"]
    ada = []
    try:
        for m in client.models.list():
            nm = m.name.replace("models/", "")
            if "gemini" in nm and not any(
                x in nm for x in ["embedding", "imagen", "veo", "aqa", "tts"]
            ):
                ada.append(nm)
    except Exception:
        pass
    hasil = [m for m in prio if m in ada] + [m for m in ada if m not in prio]
    return hasil if hasil else ["gemini-3.5-flash-lite"]

def tanya_ai_json(prompt_teks):
    models = list_model_aktif()
    for coba in range(8):
        for m in list(models):
            try:
                res = client.models.generate_content(
                    model=m,
                    contents=prompt_teks,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json"
                    ),
                )
                raw = res.text.strip()
                if raw.startswith("```"):
                    raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
                return json.loads(raw)
            except Exception as err:
                if "404" in str(err) or "NOT_FOUND" in str(err):
                    models.remove(m)
                else:
                    print(f"AI sibuk ({m}), tunggu 10d ({coba+1}/8)...")
                    time.sleep(10)
    raise RuntimeError("Server AI penuh. Coba lagi beberapa menit lagi.")

prompt = f"""
Buat naskah video vertikal TikTok/Reels explainer cepat tentang: {topik}.
Bagi menjadi 4 topik utama. Tiap topik punya 5 slide berurutan:
Definisi/Profil, Sejarah/Afiliasi, Kelebihan, Kekurangan, Contoh.
Gunakan bahasa lisan Indonesia santai ala kreator TikTok (pakai kata:
"Nah,", "Ternyata,", "Uniknya,", "Sayangnya,", "Contohnya," dan koma).
Jangan pakai simbol atau emoji.

Format JSON array wajib:
[
  {{
    "judul_topik": "Nama Topik",
    "label_bulatan": "LABEL KAPITAL (maks 12 huruf)",
    "kata_kunci_bulatan": "2 kata Inggris ikon",
    "slides": [
      {{
        "sub_judul": "DEFINISI",
        "teks_sorotan": "2-4 kata kunci layar",
        "narasi": "1 kalimat santai siap baca (10-16 kata).",
        "kata_kunci_gambar": "2 kata Inggris ilustrasi"
      }}
    ]
  }}
]
"""

data_topik = tanya_ai_json(prompt)
print(f"Sukses menyusun {len(data_topik)} topik!")

base_gf = "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins"
for fn in ["Poppins-ExtraBold.ttf", "Poppins-SemiBold.ttf"]:
    if not os.path.exists(fn):
        try:
            r = requests.get(f"{base_gf}/{fn}", timeout=15)
            if r.status_code == 200 and len(r.content) > 10000:
                open(fn, "wb").write(r.content)
        except Exception:
            pass

def get_font(sz, bold=True):
    paths = (
        ["Poppins-ExtraBold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if bold else
        ["Poppins-SemiBold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for p in paths:
        if os.path.exists(p):
            return PIL.ImageFont.truetype(p, sz)
    return PIL.ImageFont.load_default()

f_hdr = get_font(40, True)
f_jdl = get_font(42, True)
f_bdg = get_font(22, True)
f_srt = get_font(30, True)
f_sub = get_font(26, False)
f_blt = get_font(20, True)

def save_wav(fn, arr, sr=44100):
    pcm = np.clip(arr * 32767, -32767, 32767).astype(np.int16)
    with wave.open(fn, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

tp = np.linspace(0, 0.14, int(44100 * 0.14), endpoint=False)
pop_sig = np.sin(np.pi * (tp / 0.14)) * 0.42 * np.sin(2 * np.pi * (380 + 750 * (tp / 0.14)) * tp)
save_wav("pop.wav", pop_sig)

def make_bgm(dur, fn="bgm.wav"):
    sr = 44100
    tot = int(sr * (dur + 1.0))
    chords = [
        [261.63, 329.63, 392.0, 493.88],
        [220.0, 261.63, 329.63, 392.0],
        [174.61, 220.0, 261.63, 329.63],
        [196.0, 246.94, 293.66, 329.63],
    ]
    sig = np.zeros(tot, dtype=np.float32)
    for i in range(int(math.ceil((dur + 1.0) / 2.0))):
        a, b = int(i * 2.0 * sr), min(tot, int((i + 1) * 2.0 * sr))
        st = np.linspace(0, (b - a) / sr, b - a, endpoint=False)
        env = np.minimum(1.0, st / 0.15) * np.exp(-1.1 * st)
        sig[a:b] += (sum(np.sin(2 * np.pi * f * st) for f in chords[i % 4]) / 4.0 * env * 0.065).astype(np.float32)
    save_wav(fn, sig, sr)

def buat_tts(teks, fn):
    for _ in range(3):
        try:
            async def _run():
                comm = edge_tts.Communicate(teks, "id-ID-GadisNeural", rate="+8%", pitch="+2Hz")
                await comm.save(fn)
            asyncio.run(_run())
            if os.path.exists(fn) and os.path.getsize(fn) > 0:
                return
        except Exception:
            time.sleep(2)
    raise RuntimeError(f"Gagal TTS: {teks}")

px_key = os.environ["PIXABAY_API_KEY"]
cache_px, dipakai, img_idx = {}, set(), 0

def get_img(kw):
    global img_idx
    k = kw.lower().strip()
    if k not in cache_px:
        try:
            u = f"https://pixabay.com/api/?key={px_key}&q={requests.utils.quote(k)}&per_page=10"
            cache_px[k] = requests.get(u, timeout=15).json().get("hits", [])
        except Exception:
            cache_px[k] = []
    hits = cache_px[k]
    if not hits:
        if "_fb_" not in cache_px:
            u = f"https://pixabay.com/api/?key={px_key}&q=modern+business+idea&per_page=20"

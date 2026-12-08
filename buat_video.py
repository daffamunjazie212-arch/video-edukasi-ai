import os
import time
import asyncio
import requests
import PIL.Image
import edge_tts
from google import genai
from moviepy.editor import AudioFileClip, VideoFileClip, concatenate_videoclips

if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

# 1. Ambil topik dari input GitHub
topik = os.environ.get("TOPIK_VIDEO", "Perusahaan Big Four di Indonesia")

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

# Fungsi otomatis mencoba ulang & pindah model jika server AI sedang penuh (503)
def panggil_gemini(isi_prompt):
    daftar_model = ["gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash-lite"]
    for percobaan in range(4):
        for nama_model in daftar_model:
            try:
                res = client.models.generate_content(
                    model=nama_model,
                    contents=isi_prompt,
                )
                return res.text
            except Exception as e:
                print(f"Model {nama_model} sedang sibuk, mencoba alternatif dalam 5 detik...")
                time.sleep(5)
    raise RuntimeError("Server AI sedang sangat penuh. Silakan coba jalankan ulang beberapa menit lagi.")

# 2. Tulis naskah edukasi dengan Gemini AI
prompt = (
    f"Buatkan naskah narasi video YouTube edukasi tentang: {topik}. "
    "Gunakan gaya bahasa Indonesia yang santai, jelas, dan enak didengar seperti narator video edukasi populer. "
    "Jelaskan pengantar singkat, lalu bahas setiap poin atau perusahaan secara runtut mulai dari profil, sejarah/afiliasi, kelebihan, kekurangan, hingga contoh atau fakta menariknya. "
    "Tulis dalam bentuk paragraf narasi biasa siap baca dari awal sampai akhir. "
    "JANGAN gunakan tanda bintang (**), tanda pagar (#), bullet points, angka daftar, atau emoji."
)
naskah = panggil_gemini(prompt)
print("Naskah berhasil dibuat!")

# 3. Pilih kata kunci video latar (Bahasa Inggris) sesuai topik
kw_teks = panggil_gemini(
    f"Berikan 2 kata kunci bahasa Inggris paling cocok untuk mencari video latar stok tentang '{topik}'. Balas HANYA dengan 2 kata dipisah tanda +, contoh: business+office"
)
kata_kunci = kw_teks.strip().replace(" ", "+")
print(f"Kata kunci video latar: {kata_kunci}")

# 4. Ubah teks menjadi suara narator (Bahasa Indonesia)
async def buat_suara():
    communicate = edge_tts.Communicate(naskah, "id-ID-ArdiNeural")
    await communicate.save("suara.mp3")

asyncio.run(buat_suara())
print("Suara narator selesai dibuat!")

# 5. Ambil 5 video latar gratis dari Pixabay
api_key_pixabay = os.environ["PIXABAY_API_KEY"]
url = f"https://pixabay.com/api/videos/?key={api_key_pixabay}&q={kata_kunci}&per_page=5"
res = requests.get(url).json()

if not res.get("hits"):
    url = f"https://pixabay.com/api/videos/?key={api_key_pixabay}&q=business+office+city&per_page=5"
    res = requests.get(url).json()

video_files = []
for i, hit in enumerate(res.get("hits", [])):
    vids = hit["videos"]
    link = vids.get("medium", {}).get("url") or vids.get("small", {}).get("url")
    if not link:
        continue
    nama_file = f"clip_{i}.mp4"
    with open(nama_file, "wb") as f:
        f.write(requests.get(link).content)
    video_files.append(nama_file)

if not video_files:
    raise ValueError("Gagal mengunduh video dari Pixabay. Cek kembali PIXABAY_API_KEY.")

# 6. Gabungkan video latar dan suara menjadi satu file MP4
audio = AudioFileClip("suara.mp3")
durasi_total = audio.duration

clips = []
durasi_terkumpul = 0
idx = 0
while durasi_terkumpul < durasi_total:
    clip = VideoFileClip(video_files[idx % len(video_files)]).without_audio()
    clip = clip.resize((1280, 720))
    sisa = durasi_total - durasi_terkumpul
    if clip.duration > sisa:
        clip = clip.subclip(0, sisa)
    clips.append(clip)
    durasi_terkumpul += clip.duration
    idx += 1

video_final = concatenate_videoclips(clips, method="compose").set_audio(audio)
video_final.write_videofile("hasil_video.mp4", fps=24, codec="libx264", audio_codec="aac")
print("Video selesai dirender!")

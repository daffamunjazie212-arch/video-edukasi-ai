import os
import asyncio
import requests
import PIL.Image
import edge_tts
from google import genai
from moviepy.editor import AudioFileClip, VideoFileClip, concatenate_videoclips

if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

# 1. Ambil topik dari input GitHub
topik = os.environ.get("TOPIK_VIDEO", "5 Ideologi Politik Terbesar di Dunia")

# 2. Tulis naskah edukasi dengan Gemini AI
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
prompt = (
    f"Buatkan naskah narasi video YouTube edukasi tentang: {topik}. "
    "Jelaskan secara runtut mulai dari definisi, sejarah singkat, kelebihan, kekurangan, dan contohnya. "
    "Tulis dalam bentuk paragraf narasi biasa siap baca. "
    "JANGAN gunakan tanda bintang (**), tanda pagar (#), bullet points, atau emoji."
)
response = client.models.generate_content(
    model="gemini-2.5-flash",
    contents=prompt,
)
naskah = response.text
print("Naskah berhasil dibuat!")

# 3. Ubah teks menjadi suara narator (Bahasa Indonesia)
async def buat_suara():
    communicate = edge_tts.Communicate(naskah, "id-ID-ArdiNeural")
    await communicate.save("suara.mp3")

asyncio.run(buat_suara())
print("Suara narator selesai dibuat!")

# 4. Ambil 5 video latar gratis dari Pixabay
api_key_pixabay = os.environ["PIXABAY_API_KEY"]
url = f"https://pixabay.com/api/videos/?key={api_key_pixabay}&q=history+world+abstract&per_page=5"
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

# 5. Gabungkan video latar dan suara menjadi satu file MP4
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

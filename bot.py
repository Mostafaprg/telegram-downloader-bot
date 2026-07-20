import asyncio
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import quote, unquote

try:
    import yt_dlp
except ImportError:
    subprocess.run(["python", "-m", "pip", "install", "yt-dlp"], capture_output=True)
    import yt_dlp

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN", "").strip()

DOWNLOADS_DIR = Path(__file__).resolve().parent / "downloads"
DOWNLOADS_DIR.mkdir(exist_ok=True)

url_storage = {}
qualities_storage = {}

SUPPORTED_HOST_PATTERNS = {
    "youtube": [r"youtube\.com", r"youtu\.be", r"m\.youtube\.com"],
    "tiktok": [r"tiktok\.com", r"vm\.tiktok\.com", r"vt\.tiktok\.com"],
    "facebook": [r"facebook\.com", r"fb\.watch", r"fb\.gg"],
    "instagram": [r"instagram\.com", r"instagr\.am"],
}

def ensure_ffmpeg_available() -> None:
    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path is None:
        common_paths = [
            r"E:\ffmpeg-8.1.2-essentials_build\bin\ffmpeg.exe",
            r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
            r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe",
            r"C:\ffmpeg\bin\ffmpeg.exe",
            r"C:\Tools\ffmpeg\bin\ffmpeg.exe",
            r"C:\Users\Mostafa\AppData\Local\Programs\ffmpeg\bin\ffmpeg.exe",
        ]
        for candidate in common_paths:
            if os.path.exists(candidate):
                os.environ["PATH"] = os.environ.get("PATH", "") + f";{os.path.dirname(candidate)}"
                return


def detect_platform(url: str) -> str | None:
    lowered = url.lower()
    for platform, patterns in SUPPORTED_HOST_PATTERNS.items():
        if any(re.search(pattern, lowered) for pattern in patterns):
            return platform
    return None


def is_supported_url(url: str) -> bool:
    return detect_platform(url) is not None


def clean_error_message(text: str) -> str:
    text = re.sub(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])', '', text)
    text = text.replace('[0;31m', '').replace('[0m', '').replace('[0;94m', '')
    text = text.replace('ERROR:', '').strip()
    return text


def build_initial_keyboard(link_id: str, platform: str) -> InlineKeyboardMarkup:
    if platform == "tiktok":
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🎥 Download Video", callback_data=f"vid_{link_id}"),
             InlineKeyboardButton("🎵 Download Audio", callback_data=f"aud_{link_id}")],
            [InlineKeyboardButton("🖼️ Download Photo(s)", callback_data=f"pho_{link_id}")]
        ])
    else:
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🎥 Select Video Quality", callback_data=f"sel_qual_{link_id}"),
             InlineKeyboardButton("🎵 Download Audio", callback_data=f"aud_{link_id}")],
            [InlineKeyboardButton("🖼️ Download Photo", callback_data=f"pho_{link_id}")]
        ])


# ==========================================
# تيك توك
# ==========================================
def get_tiktok_data_api(url: str) -> dict:
    api_url = f"https://www.tikwm.com/api/?url={quote(url)}"
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        req = urllib.request.Request(api_url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as response:
            data = json.loads(response.read().decode('utf-8'))
            if data.get("code") == 0:
                return data.get("data", {})
    except Exception as e:
        print(f"API Error: {e}")
    return {}


def download_file_sync(url: str, path: Path):
    headers = {'User-Agent': 'Mozilla/5.0'}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp, open(path, 'wb') as f:
        shutil.copyfileobj(resp, f)


async def download_tiktok_media(action: str, url: str, temp_dir: Path) -> list[Path]:
    data = await asyncio.to_thread(get_tiktok_data_api, url)
    if not data:
        raise RuntimeError("تعذر جلب البيانات من تيك توك.")
        
    raw_title = data.get("title") or "tiktok_media"
    safe_title = re.sub(r'[\\/*?:"<>|]', "", raw_title).strip()[:50] or "media"

    if action == "video":
        if data.get("images"):
            photo_url = data["images"][0]
            audio_url = data.get("music") or data.get("play")
            photo_path = temp_dir / "photo.jpg"
            audio_path = temp_dir / "audio.mp3"
            
            await asyncio.gather(
                asyncio.to_thread(download_file_sync, photo_url, photo_path),
                asyncio.to_thread(download_file_sync, audio_url, audio_path)
            )
            output_path = temp_dir / f"{safe_title}.mp4"
            command = [
                "ffmpeg", "-y", "-loop", "1", "-framerate", "30",
                "-i", str(photo_path), "-i", str(audio_path),
                "-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage",
                "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", 
                "-shortest", str(output_path)
            ]
            await asyncio.to_thread(subprocess.run, command, capture_output=True)
            return [output_path]
        else:
            video_url = data.get("play")
            output_path = temp_dir / f"{safe_title}.mp4"
            await asyncio.to_thread(download_file_sync, video_url, output_path)
            return [output_path]
            
    elif action == "audio":
        audio_url = data.get("music") or data.get("play")
        raw_audio_path = temp_dir / "raw_audio.mp3"
        await asyncio.to_thread(download_file_sync, audio_url, raw_audio_path)
        
        final_audio = temp_dir / f"{safe_title}.mp3"
        command = ["ffmpeg", "-y", "-i", str(raw_audio_path), "-q:a", "4", str(final_audio)]
        await asyncio.to_thread(subprocess.run, command, capture_output=True)
        if final_audio.exists() and final_audio.stat().st_size > 0:
            return [final_audio]
        return [raw_audio_path]
        
    elif action == "photo":
        if data.get("images"):
            async def download_single_photo(i, img_url):
                p = temp_dir / f"photo_{i:03d}.jpg"
                try:
                    await asyncio.to_thread(download_file_sync, img_url, p)
                    if p.exists() and p.stat().st_size > 0:
                        return p
                except Exception:
                    pass
                return None

            tasks = [download_single_photo(i, u) for i, u in enumerate(data["images"])]
            results = await asyncio.gather(*tasks)
            paths = [r for r in results if r is not None]
            if not paths:
                raise RuntimeError("فشل تحميل الصور.")
            return paths
        else:
            cover_url = data.get("cover") or data.get("origin_cover")
            output_path = temp_dir / "photo.jpg"
            await asyncio.to_thread(download_file_sync, cover_url, output_path)
            return [output_path]


# ==========================================
# يوتيوب وفيس بوك (تسمية أصلية + نسبة التحميل)
# ==========================================
def get_youtube_formats(url: str) -> list[dict]:
    options = {
        "quiet": True, 
        "no_warnings": True, 
        "socket_timeout": 30,
        "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
    }
    formats_list = []
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=False)
            formats = info.get('formats', [])
            for f in formats:
                if f.get('vcodec') != 'none' and f.get('ext') == 'mp4':
                    height = f.get('height')
                    format_id = f.get('format_id')
                    if height and format_id:
                        formats_list.append({"height": height, "format_id": format_id})
        
        unique = {}
        for item in formats_list:
            unique[item['height']] = item['format_id']
        
        sorted_formats = [{"height": h, "format_id": fid} for h, fid in sorted(unique.items())]
        return sorted_formats
    except Exception as e:
        print(f"Format extraction error: {e}")
        return []


async def download_video_with_format(url: str, format_id: str, temp_dir: Path, progress_callback) -> Path:
    # استخدام العنوان الأصلي كاسم للملف
    output_template = str(temp_dir / "%(title)s.%(ext)s")
    
    def my_hook(d):
        if d['status'] == 'downloading':
            raw_p = d.get('_percent_str', '0%')
            clean_p = clean_error_message(raw_p).strip()
            asyncio.run_coroutine_threadsafe(progress_callback(f"📥 Downloading... {clean_p}"), loop)

    loop = asyncio.get_event_loop()

    options = {
        "format": f"{format_id}+bestaudio/best" if format_id else "best[ext=mp4]/best",
        "outtmpl": output_template,
        "quiet": True, 
        "noplaylist": True, 
        "no_warnings": True,
        "socket_timeout": 120,
        "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
        "progress_hooks": [my_hook],
    }
    await asyncio.to_thread(run_ytdlp_download, url, options)
    downloaded_path = find_downloaded_file(temp_dir)
    if downloaded_path:
        return downloaded_path
    raise RuntimeError("Could not download the video.")


async def download_audio(url: str, temp_dir: Path, progress_callback) -> Path:
    # استخدام العنوان الأصلي كاسم للملف الصوتي
    output_template = str(temp_dir / "%(title)s.%(ext)s")
    
    def my_hook(d):
        if d['status'] == 'downloading':
            raw_p = d.get('_percent_str', '0%')
            clean_p = clean_error_message(raw_p).strip()
            asyncio.run_coroutine_threadsafe(progress_callback(f"🎵 Downloading Audio... {clean_p}"), loop)

    loop = asyncio.get_event_loop()

    options = {
        "format": "bestaudio/best",
        "outtmpl": output_template,
        "quiet": True, 
        "noplaylist": True, 
        "no_warnings": True,
        "socket_timeout": 60,
        "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
        "progress_hooks": [my_hook],
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3"}],
    }
    await asyncio.to_thread(run_ytdlp_download, url, options)
    downloaded_path = find_downloaded_file(temp_dir)
    if downloaded_path:
        return downloaded_path
    raise RuntimeError("Could not download the audio.")


async def download_photo(url: str, temp_dir: Path) -> list[Path]:
    output_template = str(temp_dir / "%(title)s.%(ext)s")
    options = {
        "skip_download": True, 
        "writethumbnail": True, 
        "quiet": True, 
        "no_warnings": True,
        "socket_timeout": 30,
        "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
        "postprocessors": [{"key": "FFmpegThumbnailsConvertor", "format": "jpg"}],
    }
    await asyncio.to_thread(run_ytdlp_download, url, options)
    photos = sorted([p for p in temp_dir.iterdir() if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}])
    if photos:
        return photos
    raise RuntimeError("لم يتم العثور على أي صور.")


def run_ytdlp_download(url: str, options: dict) -> None:
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc


def find_downloaded_file(temp_dir: Path) -> Path | None:
    for file_path in temp_dir.iterdir():
        if file_path.is_file():
            return file_path
    return None


async def send_media(context: ContextTypes.DEFAULT_TYPE, chat_id: int, file_paths: list[Path], media_type: str) -> None:
    upload_timeout = 600

    if media_type == "photo" and len(file_paths) > 1:
        media_group = []
        file_handles = []
        try:
            for i, path in enumerate(file_paths):
                if path.exists():
                    f = open(path, "rb")
                    file_handles.append(f)
                    caption = "Downloaded via Bot" if i == 0 else None
                    media_group.append(InputMediaPhoto(media=f, caption=caption))
            
            if media_group:
                for i in range(0, len(media_group), 10):
                    chunk = media_group[i:i+10]
                    await context.bot.send_media_group(chat_id=chat_id, media=chunk, read_timeout=upload_timeout, write_timeout=upload_timeout)
        finally:
            for f in file_handles:
                try:
                    f.close()
                except Exception:
                    pass
    else:
        file_path = file_paths[0]
        if not file_path.exists():
            raise FileNotFoundError(f"The output file was not created: {file_path}")

        file_size_mb = file_path.stat().st_size / (1024 * 1024)
        caption = "Downloaded via Bot"

        with open(file_path, "rb") as file_data:
            if media_type == "video":
                if file_size_mb > 50:
                    await context.bot.send_document(chat_id=chat_id, document=file_data, filename=file_path.name, caption=caption, read_timeout=upload_timeout, write_timeout=upload_timeout)
                else:
                    await context.bot.send_video(chat_id=chat_id, video=file_data, caption=caption, read_timeout=upload_timeout, write_timeout=upload_timeout)
            elif media_type == "audio":
                if file_size_mb > 50:
                    await context.bot.send_document(chat_id=chat_id, document=file_data, filename=file_path.name, caption=caption, read_timeout=upload_timeout, write_timeout=upload_timeout)
                else:
                    await context.bot.send_audio(chat_id=chat_id, audio=file_data, caption=caption, read_timeout=upload_timeout, write_timeout=upload_timeout)
            elif media_type == "photo":
                await context.bot.send_photo(chat_id=chat_id, photo=file_data, caption=caption, read_timeout=upload_timeout, write_timeout=upload_timeout)


# ==========================================
# تشغيل البوت والتحكم الأساسي
# ==========================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Welcome! Send me any public video link from:\n\n"
        "• YouTube\n"
        "• TikTok\n"
        "• Facebook\n"
        "• Instagram"
    )

async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (update.message.text or "").strip()

    if not text:
        await update.message.reply_text("Please send a public video URL.")
        return

    if not is_supported_url(text):
        await update.message.reply_text(
            "Unsupported URL. Please send a public video link from YouTube, TikTok, Facebook, or Instagram."
        )
        return

    sent_msg = await update.message.reply_text("🔍 Analyzing link...")

    link_id = str(random.randint(10000, 99999))
    url_storage[link_id] = text
    platform = detect_platform(text)

    try:
        markup = build_initial_keyboard(link_id, platform)
        await context.bot.edit_message_text(
            "Choose an option:",
            chat_id=sent_msg.chat_id,
            message_id=sent_msg.message_id,
            reply_markup=markup
        )
    except Exception:
        await update.message.reply_text(
            "Choose an option:",
            reply_markup=build_initial_keyboard(link_id, platform),
        )

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    data_parts = query.data.split("_")
    prefix = data_parts[0]
    link_id = data_parts[-1]
    url = url_storage.get(link_id)

    if not url:
        await query.edit_message_text("عفواً، انتهت صلاحية هذا الرابط. أرسل الرابط من جديد.")
        return

    platform = detect_platform(url)
    chat_id = query.message.chat_id

    if prefix == "sel":
        await query.edit_message_text("⏳ Fetching available qualities...")
        formats = await asyncio.to_thread(get_youtube_formats, url)
        
        if not formats:
            qualities_storage[link_id] = ""
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("📥 Start Downloading Best Quality", callback_data=f"vid_{link_id}")]])
            await query.edit_message_text("لم يتم العثور على جودات مفصلة، اضغط للتحميل المباشر:", reply_markup=kb)
            return

        keyboard = []
        row = []
        for fmt in formats:
            h = fmt['height']
            fid = fmt['format_id']
            row.append(InlineKeyboardButton(f"{h}p", callback_data=f"q_{fid}_{link_id}"))
            if len(row) == 3:
                keyboard.append(row)
                row = []
        if row:
            keyboard.append(row)
            
        await query.edit_message_text("اختر الجودة المطلوبة:", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    if prefix == "q":
        format_id = data_parts[1]
        qualities_storage[link_id] = format_id
        action = "video"
    elif prefix == "vid":
        action = "video"
        if link_id not in qualities_storage:
            qualities_storage[link_id] = ""
    elif prefix == "aud":
        action = "audio"
    elif prefix == "pho":
        action = "photo"
    else:
        return

    progress_msg = await query.edit_message_text("⏳ Initializing download...")

    async def update_progress(text_status):
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=progress_msg.message_id,
                text=text_status
            )
        except Exception:
            pass

    temp_dir = Path(tempfile.mkdtemp(prefix=f"{action}_{platform}_", dir=str(DOWNLOADS_DIR)))

    try:
        if platform == "tiktok":
            await update_progress("⚡ Downloading TikTok media...")
            output_paths = await download_tiktok_media(action, url, temp_dir)
            if action == "photo" and len(output_paths) > 1:
                await update_progress("⏳ جاري رفع ألبوم الصور معاً...")
            else:
                await update_progress("⏳ Uploading to Telegram...")
                
            await send_media(context, chat_id, output_paths, action)
                
        else:
            if action == "video":
                fmt_id = qualities_storage.get(link_id, "")
                output_path = await download_video_with_format(url, fmt_id, temp_dir, update_progress)
                await update_progress("⏳ Uploading to Telegram...")
                await send_media(context, chat_id, [output_path], "video")
            elif action == "audio":
                output_path = await download_audio(url, temp_dir, update_progress)
                await update_progress("⏳ Uploading to Telegram...")
                await send_media(context, chat_id, [output_path], "audio")
            elif action == "photo":
                await update_progress("⏳ Fetching photo...")
                output_paths = await download_photo(url, temp_dir)
                await update_progress("⏳ Uploading to Telegram...")
                await send_media(context, chat_id, output_paths, "photo")
                    
        await update_progress("✅ Done!")
        
    except Exception as exc:
        clean_msg = clean_error_message(str(exc))
        await context.bot.send_message(chat_id, f"❌ Download failed: {clean_msg[:200]}")
             
    finally:
        print(f"Cleaning up Temp folder: {temp_dir}")
        shutil.rmtree(temp_dir, ignore_errors=True)


def main() -> None:
    ensure_ffmpeg_available()

    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing. Please set it in the .env file.")

    application = Application.builder().token(TOKEN).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_link))
    application.add_handler(CallbackQueryHandler(handle_callback))

    print("🤖 Bot Started and listening for messages...")
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
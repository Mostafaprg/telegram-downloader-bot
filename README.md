# Telegram Downloader Bot

A Telegram bot built with Python, python-telegram-bot v22+, and yt-dlp.
It accepts public video links from YouTube, TikTok, Facebook, and Instagram, then lets the user choose between downloading a video or audio file.

## Features

- Starts with /start and shows a welcome message.
- Accepts public video links from supported platforms.
- Displays an inline keyboard with two actions:
  - 🎥 Download Video
  - 🎵 Download Audio
- Downloads the best available quality with yt-dlp.
- Merges video and audio automatically for video downloads.
- Converts audio to MP3 with FFmpeg.
- Cleans up temporary files after each job.
- Uses a downloads folder for temporary files.

## Requirements

Install Python 3.10+ and then install the dependencies:

```bash
pip install -r requirements.txt
```

You also need FFmpeg installed and available in your PATH.

## Setup

1. Copy .env.example to .env.
2. Put your Telegram bot token in .env:

```env
BOT_TOKEN=YOUR_TOKEN
```

3. Run the bot:

```bash
python bot.py
```

## Windows run instructions

1. Open Command Prompt or PowerShell in the project folder.
2. Create and activate a virtual environment if you want:

```powershell
py -m venv venv
.\venv\Scripts\activate
```

3. Install dependencies:

```powershell
pip install -r requirements.txt
```

4. Install FFmpeg and make sure the ffmpeg executable is available in PATH.
5. Copy .env.example to .env and edit the bot token.
6. Start the bot:

```powershell
python bot.py
```

If you are using Windows and FFmpeg is not in PATH, install it from https://www.ffmpeg.org/download.html and add the bin folder to your environment variables.

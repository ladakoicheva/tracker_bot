# Voice Time Tracker Bot

A Telegram bot for tracking work time using voice messages. No need to hit Start/Stop for every single task: start your workday once and send a quick voice note whenever you finish a task. The bot automatically calculates duration, transcribes and summarizes your work, and delivers a daily PDF report with analytics.

## Features

- **Voice-First Time Tracking:** Processes Telegram `.ogg` voice messages directly.
- **Russian and Ukrainian:** Local faster-whisper language detection routes Russian speech to DeepSeek ASR and transcribes Ukrainian locally; DeepSeek analyzes the transcript. The first request downloads the `small` model, and CPU and memory usage increase. Language detection and transcription can make mistakes.
- **AI Summarization:** Automatic transcription, concise task title extraction, and break/lunch detection.
- **Daily PDF Reports:** Clean A4 layout featuring KPI cards (Total Worked, Tasks, Breaks, Daily Focus %), top task highlight, a horizontal task distribution bar chart, and a detailed breakdown table. The daily text summary also shows total work time from the first of the current month through today, excluding breaks.
- **Scheduled Auto-Reports:** Automatically sends daily summaries and PDF reports at a configured time (`DAILY_REPORT_TIME`) and resets active timers.
- **Analytics & Archive:** Dark-themed PNG bar charts for 1, 7, or 14 days, month-to-date, custom periods (`/analytics N`, 1–31 days), and full access to past months' archives.

## Tech Stack

- **Language:** Python 3.15+
- **Telegram Bot:** `aiogram` (async polling)
- **AI:** `faster-whisper`, DeepSeek, `google-genai` (Gemini fallback) and `pydantic` (structured JSON output)
- **Database:** `sqlite3`
- **Charts:** `matplotlib` (`Agg` backend)
- **PDF Generation:** `weasyprint` (HTML/CSS to PDF)
- **Scheduler:** `apscheduler` (`AsyncIOScheduler`)

## Project Structure

```text
.
├── bot.py              # Entry point, aiogram handlers, keyboards, and scheduler
├── db.py               # SQLite schema, user timer state, and task queries
├── ai_service.py       # Voice transcription and analysis
├── charts.py           # Period analytics PNG bar chart generator (1–31 days)
├── pdf_report.py       # Daily PDF report generator (HTML/CSS + embedded chart)
├── requirements.txt    # Python dependencies
├── env.example         # Environment variables template
└── .gitignore
```

## Setup & Installation

### 1. Clone & Create Virtual Environment

```bash
git clone <repository-url>
cd tracker_bot
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install System Dependencies (WeasyPrint)

- **macOS (Homebrew):**
  ```bash
  brew install pango
  ```
- **Linux (Debian/Ubuntu, Docker):**
  ```bash
  sudo apt-get update && sudo apt-get install -y libpango-1.0-0 libpangoft2-1.0-0
  ```

### 3. Install Python Dependencies

```bash
pip install -r requirements.txt
```

Voice processing requires `DEEPSEEK_API_KEY`; the existing Gemini fallback still uses `GEMINI_API_KEY` if DeepSeek fails. Faster-whisper uses PyAV's bundled FFmpeg libraries without requiring a separate FFmpeg installation.

For Docker, `.env` and local databases are excluded from the build context. Pass configuration at runtime and mount a volume for the database, for example:

```bash
docker build -t tracker-bot .
docker run --env-file .env -e DB_PATH=/data/tracker.db -v tracker_data:/data tracker-bot
```

### 4. Configure Environment Variables

Copy `env.example` to `.env` and fill in your credentials:

```env
BOT_TOKEN=your_telegram_bot_token
GEMINI_API_KEY=your_google_ai_studio_api_key
DEEPSEEK_API_KEY=your_deepseek_api_key
TIMEZONE=Europe/Kyiv
DAILY_REPORT_TIME=21:00
OWNER_TELEGRAM_ID=
DB_PATH=tracker.db
```

`OWNER_TELEGRAM_ID` is the numeric Telegram ID of the account allowed to control the timer and add tasks. Configure it for @Egor123komp in every deployment. All users can view that account's daily reports, analytics, and archive; other users cannot modify its records. Scheduled reports are sent only to the owner.

### 5. Run the Bot

```bash
python bot.py
```

> **macOS (Apple Silicon) Note:** If you encounter `OSError: cannot load library 'libgobject-2.0-0'`, pass the Homebrew library path when running:
> ```bash
> DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib python bot.py
> ```

## Usage

1. Tap **«▶️ Старт / Продовжити»** at the start of your workday to set the initial timestamp.
2. Send a **voice message** after completing a task—duration is calculated automatically from the previous timestamp.
3. Tap **«☕ Пауза»** to pause time tracking.
4. Tap **«📋 Підсумок дня»** to get an instant summary and daily PDF report.
5. Tap **«📈 Аналітика»** or run `/analytics 7` (any number from 1 to 31) to view work charts and browse past months.
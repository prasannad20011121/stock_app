"""Paths and private settings. Keys are read from .env and never leave this process."""
import os
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("STOCK_DATA_DIR") or ROOT / "data")
DB_PATH = DATA_DIR / "stocks.db"
# outside the app's folder, so it survives if that folder is deleted
BACKUP_DIR = Path(os.getenv("BACKUP_DIR") or Path.home() / "Stock Analyser backups")
FRONTEND_DIST = ROOT / "frontend" / "dist"

API = 4  # raised when the screens need a newer server, so they can ask for a restart (see API in frontend/src/api.ts)
HOST = "127.0.0.1"  # this computer only: the app has no login
PORT = int(os.getenv("PORT") or 8000)

UPSTOX_TOKEN = (os.getenv("UPSTOX_TOKEN") or "").strip()
ALL_STOCKS = (os.getenv("STOCKS") or "all").strip().lower() != "nifty500"
NSE_LIVE = (os.getenv("NSE_LIVE") or "on").strip().lower() not in ("off", "no", "0", "false")
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = (os.getenv("TELEGRAM_CHAT_ID") or "").strip()
STREAMLIT_PASSWORD = (os.getenv("STREAMLIT_PASSWORD") or "").strip()

USER_AGENT = "StockAnalyser/1.0 (personal use)"
IST = timezone(timedelta(hours=5, minutes=30))

HISTORY_YEARS = 10
YAHOO_DELAY = 1.0  # seconds between requests, to stay polite
NSE_DELAY = 0.7
NSE_READY = time(18, 30)  # the daily file is normally out by now
MARKET_OPEN, MARKET_CLOSE = time(9, 15), time(15, 30)
LAST_PRICES = time(15, 45)  # keep asking a little longer, because NSE's free prices run a few minutes behind
HOLIDAY_SURE = time(9, 45)

NIFTY50, NIFTY500 = "^NSEI", "^CRSLDX"
DEFAULT_WEIGHTS = {"momentum": 40, "quality": 35, "valuation": 25}


def now_ist() -> datetime:
    return datetime.now(IST)


def market_is_open(moment: datetime | None = None) -> bool:
    moment = moment or now_ist()
    return moment.weekday() < 5 and MARKET_OPEN <= moment.time() <= MARKET_CLOSE

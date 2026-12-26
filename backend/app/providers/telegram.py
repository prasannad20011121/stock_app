"""Sends alert messages through the user's own Telegram bot."""
import httpx

from .. import config


def configured() -> bool:
    return bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)


def send(text: str) -> None:
    try:
        r = httpx.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage", timeout=15,
                       json={"chat_id": config.TELEGRAM_CHAT_ID, "text": text, "disable_web_page_preview": True})
    except httpx.HTTPError as e:
        raise RuntimeError(f"Could not reach Telegram ({type(e).__name__})") from None  # the URL holds the token
    if r.status_code != 200:
        try:
            reason = r.json().get("description", "unknown error")
        except ValueError:
            reason = f"status {r.status_code}"
        raise RuntimeError(f"Telegram refused the message: {reason}")

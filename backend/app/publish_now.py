"""Run by publish.bat: makes the password the first time, then uploads the results once."""
import re
import secrets

from . import config, db
from .services import publish

LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alikes such as l and 1


def make_password() -> None:
    word = "-".join("".join(secrets.choice(LETTERS) for _ in range(5)) for _ in range(4))
    env = config.ROOT / ".env"
    text = env.read_text(encoding="utf-8") if env.exists() else ""
    line = f"STREAMLIT_PASSWORD={word}"
    text = re.sub(r"(?m)^STREAMLIT_PASSWORD=[ \t]*$", line, text) if re.search(r"(?m)^STREAMLIT_PASSWORD=", text) else text.rstrip() + f"\n\n# Password for the online page\n{line}\n"
    env.write_text(text.lstrip(), encoding="utf-8")
    config.STREAMLIT_PASSWORD = word
    print("  Made a password for the online page and saved it in the .env file.")


def main() -> int:
    db.init()
    if not config.STREAMLIT_PASSWORD:
        make_password()
    print("  Uploading the encrypted results. If a GitHub window opens, sign in there...")
    try:
        publish.publish(ask=True)
    except Exception as e:
        print(f"\n  The upload did not work: {e}\n")
        return 1
    print("\n  Done. The online page shows the new results within about 10 minutes.\n"
          "  To open it, viewers type the STREAMLIT_PASSWORD from your .env file.\n"
          "  From now on the app uploads by itself after every evening update. Restart it once if it is open now.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

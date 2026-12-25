"""One-time Telegram login by QR code (no login code needed).

Creates data/telegram.session used by the telegram source adapter.
Run: .venv/bin/python scripts/tg_login_qr.py
Then scan the QR in Telegram on the phone: Settings -> Devices -> Link Desktop Device.
"""

from __future__ import annotations

import asyncio
import sys
from getpass import getpass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import qrcode
from telethon import TelegramClient
from telethon.errors import PasswordHashInvalidError, SessionPasswordNeededError

from app.config import load_config

MAX_QR_REFRESHES = 10


def render_qr(url: str) -> str:
    qr = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_L)
    qr.add_data(url)
    matrix = qr.get_matrix()
    if len(matrix) % 2:
        matrix.append([False] * len(matrix[0]))
    glyphs = {(True, True): "█", (True, False): "▀", (False, True): "▄", (False, False): " "}
    # Explicit black-on-white so the code scans in dark terminals too.
    return "\n".join(
        "\033[38;5;16;48;5;231m" + "".join(glyphs[pair] for pair in zip(top, bottom)) + "\033[0m"
        for top, bottom in zip(matrix[::2], matrix[1::2])
    )


async def login(client: TelegramClient) -> bool:
    qr = await client.qr_login()
    for _ in range(MAX_QR_REFRESHES):
        print("\033[2J\033[H" + render_qr(qr.url))
        print("\nIn Telegram on your phone: Settings -> Devices -> Link Desktop Device.")
        print("Scan the QR code. It refreshes by itself about every 30 seconds.", flush=True)
        try:
            await qr.wait()
            return True
        except asyncio.TimeoutError:
            await qr.recreate()
        except SessionPasswordNeededError:
            print("\nQR code accepted. Enter your Telegram cloud password (typing is hidden).")
            for _ in range(3):
                try:
                    await client.sign_in(password=getpass("Password: "))
                    return True
                except PasswordHashInvalidError:
                    print("Wrong password.")
            return False
    return False


async def main() -> None:
    cfg = load_config().telegram
    if not cfg.api_id or not cfg.api_hash:
        raise SystemExit("Set TG_API_ID and TG_API_HASH in .env")
    client = TelegramClient(str(cfg.session_path.with_suffix("")), cfg.api_id, cfg.api_hash)
    await client.connect()
    try:
        if not await client.is_user_authorized() and not await login(client):
            raise SystemExit("Login failed. Run the script again.")
        print("\nDone: logged in, session saved.")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())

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
        print("\nTelegram на телефоне: Настройки -> Устройства -> Подключить устройство.")
        print("Отсканируйте QR. Он обновляется сам примерно каждые 30 секунд.", flush=True)
        try:
            await qr.wait()
            return True
        except asyncio.TimeoutError:
            await qr.recreate()
        except SessionPasswordNeededError:
            print("\nQR принят. Нужен облачный пароль Telegram (символы не видны).")
            for _ in range(3):
                try:
                    await client.sign_in(password=getpass("Пароль: "))
                    return True
                except PasswordHashInvalidError:
                    print("Неверный пароль.")
            return False
    return False


async def main() -> None:
    cfg = load_config().telegram
    if not cfg.api_id or not cfg.api_hash:
        raise SystemExit("Заполните TG_API_ID и TG_API_HASH в .env")
    client = TelegramClient(str(cfg.session_path.with_suffix("")), cfg.api_id, cfg.api_hash)
    await client.connect()
    try:
        if not await client.is_user_authorized() and not await login(client):
            raise SystemExit("Вход не выполнен. Запустите скрипт ещё раз.")
        print("\nГотово: вход выполнен, сессия сохранена.")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())

"""
start.py — Inicia Bot + Servidor em paralelo
=============================================
Roda ambos (bot Telegram e servidor Flask) em threads separadas.
Ideal para Railway.app (único processo, duas threads).

Deploy Railway:
  Start Command: python start.py
"""

import threading
import logging
import os

log = logging.getLogger(__name__)

def run_server():
    from server import app
    from config import PORT
    os.makedirs(os.path.join(os.path.dirname(__file__), "uploads"), exist_ok=True)
    log.info(f"Flask server iniciando na porta {PORT}")
    app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)

def run_bot():
    from telegram_bot import main as bot_main
    log.info("Telegram bot iniciando...")
    bot_main()

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    # Thread do servidor Flask (daemon = encerra junto com o processo principal)
    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()

    # Bot roda no processo principal (blocking)
    run_bot()

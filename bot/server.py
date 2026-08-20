"""
server.py — Servidor Flask seguro
==================================
Rotas:
  GET /d/<token>       → Valida token e serve a página customizada ao lead
  GET /apk/<token>     → Valida token e faz stream seguro do APK
  GET /img/<token>     → Serve imagem do app (para o JS do frontend)
  GET /health          → Health check (Railway/Render usam isso)
"""

import logging
import mimetypes
import os
import threading
import time
from collections import defaultdict
from pathlib import Path

from flask import Flask, abort, jsonify, render_template_string, send_file, request

from config import BASE_URL, PORT, UPLOADS_DIR
from token_engine import TokenError, validate_token

# ──────────────────────────────────────────────
#  Setup
# ──────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)

app = Flask(__name__)

# ──────────────────────────────────────────────
#  Rate limiting simples (sem banco de dados)
#  Máx 3 acessos por IP por token por hora
# ──────────────────────────────────────────────

_rate_lock = threading.Lock()
_rate_store: dict = defaultdict(list)  # {ip+token: [timestamps]}

RATE_LIMIT = 3
RATE_WINDOW = 3600  # 1 hora em segundos


def _check_rate_limit(ip: str, token_key: str) -> bool:
    """Retorna True se o acesso for permitido, False se bloqueado."""
    key = f"{ip}:{token_key[:20]}"
    now = time.time()
    with _rate_lock:
        timestamps = _rate_store[key]
        # Remove timestamps fora da janela
        _rate_store[key] = [t for t in timestamps if now - t < RATE_WINDOW]
        if len(_rate_store[key]) >= RATE_LIMIT:
            return False
        _rate_store[key].append(now)
        return True


def _get_client_ip() -> str:
    """Pega o IP real mesmo atrás de proxy/Railway."""
    return (
        request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        or request.remote_addr
        or "unknown"
    )


# ──────────────────────────────────────────────
#  Template HTML da página do lead
#  Injeta os dados do token diretamente no HTML
#  sem alterar o index.html original
# ──────────────────────────────────────────────

PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="pt" dir="ltr">
<head>
  <meta name="referrer" content="origin">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta property="og:image" content="{{ img_url }}">
  <meta name="description" property="og:description" content="Tenha toda a verdade em suas mãos">
  <link rel="shortcut icon" href="{{ static_base }}/icon-play-store.ico">
  <link rel="stylesheet" href="{{ static_base }}/css/index.css">
  <link rel="stylesheet" href="{{ static_base }}/css/font.css">
  <link rel="stylesheet" href="{{ static_base }}/css/page.css">
  <title id="main-title">{{ app_name }} - Google Play</title>
  <script>
    // Dados do app injetados pelo servidor — sem banco de dados
    window.__APP_DATA__ = {
      appName:     {{ app_name | tojson }},
      imgUrl:      {{ img_url | tojson }},
      downloadUrl: {{ download_url | tojson }},
      expiresIn:   {{ expires_in }}
    };
  </script>
</head>
<body id="yDmH0d" class="tQj5Y ghyPEc IqBfM ecJEib EWZcud EIlDfe cjGgHb d8Etdd LcUz9d" style="min-height: 756px;">
<c-wiz id="kO001e" autoupdate="" c-wiz="">
<header class="S3WLMd" role="banner">
<nav class="oPjgQb">
<a class="f0UV3d" href="{{ download_url }}">
<img style="margin-right: 8px;height: 40px;width: 40px;" src="{{ static_base }}/images/iconplaystore.webp">
<span class="google-play-text">google_logo Play</span>
</a>
<div class="oc9n0c">
<div>
<button class="VfPpkd-Bz112c-LgbsSe yHy1rc eT1oJ mN1ivc">
<div class="VfPpkd-Bz112c-Jh9lGc"></div>
<div class="VfPpkd-Bz112c-J1Ukfc-LhBDec"></div>
<i class="google-material-icons r9optf">search</i>
</button>
</div>
</div>
</nav>
<c-wiz autoupdate="" c-wiz="">
<div class="P7NFWb ">
<nav class="yyaGpb">
<a class="uEz1ib VuUAje" href="{{ download_url }}">
<div class="jb05Ib">
<svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" class="VuUAje">
<path fill-rule="evenodd" clip-rule="evenodd" d="M15 4H18C19.1 4 20 4.9 20 6V9C20 10.1 19.1 11 18 11H15C13.9 11 13 10.1 13 9V6C13 4.9 13.9 4 15 4ZM9 13H6C4.9 13 4 13.9 4 15V18C4 19.1 4.9 20 6 20H9C10.1 20 11 19.1 11 18V15C11 13.9 10.1 13 9 13ZM18 13H15C13.9 13 13 13.9 13 15V18C13 19.1 13.9 20 15 20H18C19.1 20 20 19.1 20 18V15C20 13.9 19.1 13 18 13ZM9 4H6C4.9 4 4 4.9 4 6V9C4 10.1 4.9 11 6 11H9C10.1 11 11 10.1 11 9V6C11 4.9 10.1 4 9 4Z"></path>
</svg>
</div>
<div class="WL3b7c">Apps</div>
</a>
</nav>
</div>
</c-wiz>
</header>
<div></div>
</c-wiz>
<c-wiz class="SSPGKf Czez9d" autoupdate="" view="" c-wiz="">
<div class="T4LgNb ">
<div class="kFwPee">
<div></div>
<div class="tU8Y5c">
<div>
<div class="dzkqwc">
<div class="wkMJlb YWi3ub">
<c-wiz c-wiz="">
<div class="Mqg6jb Mhrnjf">
<img src="{{ img_url }}" class="T75of nm4vBd arM4bb" alt="Imagem do ícone">
</div>
<div class="hnnXjf">
<div class="Il7kR">
<img src="{{ img_url }}" class="T75of cN0oRe fFmL2e" alt="Imagem do ícone">
<div>
<h1 class="Fd93Bb F5UCq p5VxAd">
<span>{{ app_name }}</span>
</h1>
<div class="tv4jIf">
<div class="Vbfug auoIOc">
<a href="{{ download_url }}">
<span>Death Lord</span>
</a>
</div>
</div>
</div>
</div>
<div class="JU1wdd">
<div class="l8YSdd">
<div class="w7Iutd">
<div class="wVqUob">
<div class="ClM7O">
<div>
<div class="TT9eCd">5,0<i class="google-material-icons ERwvGb">star</i></div>
</div>
</div>
<div class="g1rdde">404 mil avaliacoes</div>
</div>
<div class="wVqUob">
<div class="ClM7O">100&nbsp;mi+</div>
<div class="g1rdde">Downloads</div>
</div>
<div class="wVqUob">
<div class="ClM7O">
<img src="{{ static_base }}/images/18%2B.webp" class="T75of xGa6dd">
</div>
<div class="g1rdde">
<span>Classificado para maiores de 18 anos</span>
</div>
</div>
</div>
</div>
</div>
</div>
</c-wiz>
<div class="kk2r5b">
<div class="edaMIf">
<div class="bGJWSe">
<c-wiz class="FuSudc" autoupdate="" c-wiz="">
<div class="VAgTTd LMcLV">
<div>
<div class="u4ICaf">
<div class="VfPpkd-dgl2Hf-ppHlrf-sM5MNb">
<button class="VfPpkd-LgbsSe VfPpkd-LgbsSe-OWXEXe-k8QpJ VfPpkd-LgbsSe-OWXEXe-dgl2Hf nCP5yc AjY5Oe DuMIQc LQeN7 MjT6xe sOCCfd brKGGd BhQfub zwjsl">
<div class="VfPpkd-Jh9lGc"></div>
<div class="VfPpkd-J1Ukfc-LhBDec"></div>
<a class="VfPpkd-RLmnJb" href="{{ download_url }}" style="display: flex;justify-content: center;align-items: center;">
<p class="VfPpkd-vQzf8d">instalar</p>
</a>
</button>
</div>
</div>
</div>
</div>
</c-wiz>
</div>
</div>
</div>
</div>
</div>
</div>
</div>
</div>
</div>
</c-wiz>

<script src="{{ static_base }}/js/app_loader.js"></script>
</body>
</html>"""


# ──────────────────────────────────────────────
#  Rotas
# ──────────────────────────────────────────────

@app.route("/health")
def health():
    """Health check para Railway/Render."""
    return jsonify({"status": "ok", "time": int(time.time())})


@app.route("/d/<path:token>")
def serve_page(token: str):
    """
    Valida o token e serve a página customizada do app para o lead.
    """
    ip = _get_client_ip()

    # Rate limit
    if not _check_rate_limit(ip, token):
        log.warning(f"Rate limit atingido — IP: {ip}")
        abort(429)

    # Validação do token
    try:
        payload = validate_token(token)
    except TokenError as e:
        log.warning(f"Token inválido ({e}) — IP: {ip}")
        abort(410)  # Gone — link expirado ou inválido

    # Paths dos arquivos
    apk_path = Path(UPLOADS_DIR) / payload["apk"]
    img_path  = Path(UPLOADS_DIR) / payload["img"]

    if not apk_path.exists():
        log.error(f"APK não encontrado: {payload['apk']}")
        abort(404)

    img_url      = f"{BASE_URL}/img/{token}"
    download_url = f"{BASE_URL}/apk/{token}"
    static_base  = BASE_URL

    # Calcula expiração em segundos
    expires_in = max(0, payload["exp"] - int(time.time()))

    log.info(f"Página servida — app: {payload['app']} | IP: {ip}")

    html = render_template_string(
        PAGE_TEMPLATE,
        app_name=payload["app"],
        img_url=img_url,
        download_url=download_url,
        static_base=static_base,
        expires_in=expires_in,
    )
    return html, 200, {"Content-Type": "text/html; charset=utf-8"}


@app.route("/apk/<path:token>")
def serve_apk(token: str):
    """
    Valida token e faz stream seguro do APK ao lead.
    Headers corretos para Android reconhecer como APK.
    """
    ip = _get_client_ip()

    # Rate limit separado para downloads
    if not _check_rate_limit(ip, f"apk:{token}"):
        log.warning(f"Rate limit de download — IP: {ip}")
        abort(429)

    try:
        payload = validate_token(token)
    except TokenError as e:
        log.warning(f"Token de APK inválido ({e}) — IP: {ip}")
        abort(410)

    apk_path = Path(UPLOADS_DIR) / payload["apk"]

    if not apk_path.exists():
        abort(404)

    log.info(f"APK baixado — app: {payload['app']} | file: {payload['apk']} | IP: {ip}")

    return send_file(
        apk_path,
        mimetype="application/vnd.android.package-archive",
        as_attachment=True,
        download_name=f"{payload['app'].replace(' ', '_')}.apk",
    )


@app.route("/img/<path:token>")
def serve_image(token: str):
    """
    Serve a imagem do app com validação de token.
    """
    try:
        payload = validate_token(token)
    except TokenError:
        abort(410)

    img_path = Path(UPLOADS_DIR) / payload["img"]

    if not img_path.exists():
        abort(404)

    ext = Path(payload["img"]).suffix.lower()
    mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".png": "image/png", ".webp": "image/webp"}
    mime = mime_map.get(ext, "image/jpeg")

    return send_file(img_path, mimetype=mime)


# ──────────────────────────────────────────────
#  Página de erro customizada (sem expor info)
# ──────────────────────────────────────────────

@app.errorhandler(410)
def link_expired(e):
    return """<html><head><title>Link Inválido</title>
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <style>body{font-family:sans-serif;display:flex;align-items:center;justify-content:center;
    min-height:100vh;margin:0;background:#f1f3f4;}
    .box{text-align:center;padding:40px;background:#fff;border-radius:12px;box-shadow:0 2px 8px #0001;}
    h1{color:#d93025;font-size:1.4rem;}p{color:#5f6368;}</style></head>
    <body><div class="box">
    <h1>🔗 Link Inválido ou Expirado</h1>
    <p>Este link não está mais disponível.</p>
    </div></body></html>""", 410


@app.errorhandler(429)
def rate_limited(e):
    return """<html><head><title>Muitas Tentativas</title>
    <style>body{font-family:sans-serif;display:flex;align-items:center;justify-content:center;
    min-height:100vh;margin:0;background:#f1f3f4;}
    .box{text-align:center;padding:40px;background:#fff;border-radius:12px;}
    h1{color:#d93025;}p{color:#5f6368;}</style></head>
    <body><div class="box">
    <h1>⏳ Muitas Tentativas</h1>
    <p>Tente novamente mais tarde.</p>
    </div></body></html>""", 429


# ──────────────────────────────────────────────
#  Entry point
# ──────────────────────────────────────────────

if __name__ == "__main__":
    os.makedirs(UPLOADS_DIR, exist_ok=True)
    log.info(f"🚀 Servidor iniciado em {BASE_URL}:{PORT}")
    app.run(host="0.0.0.0", port=PORT, debug=False)

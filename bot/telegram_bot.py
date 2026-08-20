"""
telegram_bot.py — Bot Telegram para operadores
================================================
Comandos disponíveis:
  /start     → Boas-vindas e instruções
  /upload    → Inicia o fluxo de upload de APK + imagem
  /newlink   → Gera novo link para o último APK (sem re-upload)
  /status    → Mostra informações do último APK carregado
  /cancel    → Cancela operação em andamento
  /help      → Lista de comandos

Fluxo de upload:
  1. Operador envia /upload
  2. Bot pede o APK
  3. Operador envia o arquivo .apk
  4. Bot pede a imagem do app
  5. Operador envia a imagem (jpg/png/webp)
  6. Bot gera token HMAC 24h, salva arquivos, envia URL de volta
"""

import logging
import os
import uuid
from pathlib import Path

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from config import (
    ALLOWED_IMAGE_EXTENSIONS,
    ALLOWED_OPERATORS,
    BASE_URL,
    BOT_TOKEN,
    MAX_APK_SIZE,
    UPLOADS_DIR,
)
from token_engine import (
    build_lead_url,
    format_expiry,
    generate_token,
    validate_token,
)

# ──────────────────────────────────────────────
#  Setup
# ──────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)

# Estados do ConversationHandler
WAITING_APK   = 1
WAITING_IMAGE = 2

# Chave de contexto para guardar dados temporários
CTX_APK = "pending_apk"


# ──────────────────────────────────────────────
#  Guard: só operadores autorizados
# ──────────────────────────────────────────────

def _is_authorized(user_id: int) -> bool:
    if not ALLOWED_OPERATORS or ALLOWED_OPERATORS == [0]:
        return True  # Sem restrição se não configurado
    return user_id in ALLOWED_OPERATORS


async def _auth_guard(update: Update) -> bool:
    uid = update.effective_user.id
    if not _is_authorized(uid):
        await update.message.reply_text(
            "❌ Acesso negado. Você não está autorizado a usar este bot."
        )
        log.warning(f"Tentativa de acesso não autorizado: user_id={uid}")
        return False
    return True


# ──────────────────────────────────────────────
#  /start
# ──────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await _auth_guard(update):
        return

    text = (
        "🤖 *Bot de APK — Gerador de Links Seguros*\n\n"
        "Use os comandos abaixo:\n\n"
        "📤 /upload — Enviar novo APK e gerar link único\n"
        "🔗 /newlink — Gerar novo link para APK existente\n"
        "ℹ️ /status — Status do último APK carregado\n"
        "❓ /help — Ajuda\n\n"
        "_Links expiram automaticamente em 24 horas._"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


# ──────────────────────────────────────────────
#  /help
# ──────────────────────────────────────────────

async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await _auth_guard(update):
        return

    text = (
        "📋 *Comandos disponíveis:*\n\n"
        "• /upload — Inicia upload de APK + imagem\n"
        "• /newlink — Novo link para último APK (sem re-upload)\n"
        "• /status — Info do último APK em memória\n"
        "• /cancel — Cancela operação atual\n\n"
        "⚙️ *Como funciona:*\n"
        "1. Envie /upload\n"
        "2. Envie o arquivo `.apk`\n"
        "3. Envie a imagem do app (JPG/PNG/WEBP)\n"
        "4. Receba o link único criptografado ✅\n\n"
        "🔐 *Segurança:*\n"
        "• Link válido por *24 horas* apenas\n"
        "• Token HMAC-SHA256 (impossível de falsificar)\n"
        "• Rate limit: máx 3 acessos por IP por hora\n"
        "• Acesso direto ao APK bloqueado"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


# ──────────────────────────────────────────────
#  /upload — passo 1: pedir APK
# ──────────────────────────────────────────────

async def cmd_upload(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await _auth_guard(update):
        return ConversationHandler.END

    ctx.user_data.clear()

    await update.message.reply_text(
        "📤 *Envie o arquivo APK agora.*\n\n"
        "• Formato: `.apk`\n"
        f"• Tamanho máximo: {MAX_APK_SIZE // (1024*1024)}MB\n\n"
        "Envie /cancel para cancelar.",
        parse_mode="Markdown",
    )
    return WAITING_APK


# ──────────────────────────────────────────────
#  /upload — passo 2: receber APK
# ──────────────────────────────────────────────

async def receive_apk(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await _auth_guard(update):
        return ConversationHandler.END

    doc = update.message.document

    # Validação: precisa ser document (não photo, não audio, etc.)
    if not doc:
        await update.message.reply_text(
            "❌ Envie o arquivo como *documento*, não como arquivo comprimido.\n"
            "Tente novamente ou /cancel.",
            parse_mode="Markdown",
        )
        return WAITING_APK

    # Validação de extensão
    fname = doc.file_name or ""
    if not fname.lower().endswith(".apk"):
        await update.message.reply_text(
            f"❌ Arquivo `{fname}` não é um APK válido.\n"
            "Envie um arquivo com extensão `.apk`.",
            parse_mode="Markdown",
        )
        return WAITING_APK

    # Validação de tamanho
    if doc.file_size and doc.file_size > MAX_APK_SIZE:
        size_mb = doc.file_size // (1024 * 1024)
        await update.message.reply_text(
            f"❌ APK muito grande: {size_mb}MB.\n"
            f"Máximo permitido: {MAX_APK_SIZE // (1024*1024)}MB.",
        )
        return WAITING_APK

    # Gerar nome único para salvar
    apk_uuid = str(uuid.uuid4())
    apk_filename = f"{apk_uuid}.apk"
    apk_path = Path(UPLOADS_DIR) / apk_filename

    # Download do arquivo
    wait_msg = await update.message.reply_text("⏳ Baixando APK do Telegram...")

    try:
        os.makedirs(UPLOADS_DIR, exist_ok=True)
        tg_file = await doc.get_file()
        await tg_file.download_to_drive(str(apk_path))
    except Exception as e:
        log.error(f"Erro ao baixar APK: {e}")
        await wait_msg.edit_text(f"❌ Erro ao baixar o APK: {e}")
        return WAITING_APK

    file_size_mb = apk_path.stat().st_size / (1024 * 1024)
    log.info(f"APK salvo: {apk_filename} ({file_size_mb:.1f}MB)")

    # Guarda no contexto para o próximo passo
    ctx.user_data[CTX_APK] = {
        "apk_filename": apk_filename,
        "original_name": fname,
    }

    await wait_msg.edit_text(
        f"✅ APK recebido: `{fname}` ({file_size_mb:.1f}MB)\n\n"
        "🖼️ *Agora envie a imagem do app* (JPG, PNG ou WEBP).\n"
        "Esta imagem será exibida como ícone na página do lead.",
        parse_mode="Markdown",
    )
    return WAITING_IMAGE


# ──────────────────────────────────────────────
#  /upload — passo 3: receber imagem
# ──────────────────────────────────────────────

async def receive_image(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await _auth_guard(update):
        return ConversationHandler.END

    pending = ctx.user_data.get(CTX_APK)
    if not pending:
        await update.message.reply_text("❌ Sessão expirada. Use /upload novamente.")
        return ConversationHandler.END

    # Aceita documento ou foto
    img_file  = None
    img_fname = None

    if update.message.document:
        doc = update.message.document
        ext = Path(doc.file_name or "").suffix.lower()
        if ext not in ALLOWED_IMAGE_EXTENSIONS:
            await update.message.reply_text(
                f"❌ Formato de imagem não suportado: `{ext}`\n"
                "Use JPG, PNG ou WEBP.",
                parse_mode="Markdown",
            )
            return WAITING_IMAGE
        img_file  = doc
        img_fname = doc.file_name

    elif update.message.photo:
        # Pega a maior resolução
        img_file  = update.message.photo[-1]
        img_fname = "image.jpg"

    else:
        await update.message.reply_text(
            "❌ Envie uma imagem (JPG, PNG ou WEBP) ou /cancel."
        )
        return WAITING_IMAGE

    # Gerar nome único
    img_uuid     = str(uuid.uuid4())
    img_ext      = Path(img_fname).suffix.lower() if img_fname else ".jpg"
    if not img_ext or img_ext not in ALLOWED_IMAGE_EXTENSIONS:
        img_ext = ".jpg"
    img_filename = f"{img_uuid}{img_ext}"
    img_path     = Path(UPLOADS_DIR) / img_filename

    wait_msg = await update.message.reply_text("⏳ Processando imagem...")

    try:
        tg_file = await img_file.get_file()
        await tg_file.download_to_drive(str(img_path))
    except Exception as e:
        log.error(f"Erro ao baixar imagem: {e}")
        await wait_msg.edit_text(f"❌ Erro ao baixar a imagem: {e}")
        return WAITING_IMAGE

    log.info(f"Imagem salva: {img_filename}")

    # Pedir nome do app
    ctx.user_data[CTX_APK]["img_filename"] = img_filename

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("Engenharia Social", callback_data="name:Engenharia Social")],
        [InlineKeyboardButton("Monitor Parental", callback_data="name:Monitor Parental")],
        [InlineKeyboardButton("Rastreador GPS", callback_data="name:Rastreador GPS")],
        [InlineKeyboardButton("✏️ Digitar nome personalizado", callback_data="name:__custom__")],
    ])

    await wait_msg.edit_text(
        "✅ Imagem recebida!\n\n"
        "📝 *Escolha o nome do app para a página:*",
        reply_markup=keyboard,
        parse_mode="Markdown",
    )
    return WAITING_IMAGE


# ──────────────────────────────────────────────
#  Callback: nome do app escolhido
# ──────────────────────────────────────────────

async def callback_app_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    data = query.data  # "name:NomeDoApp" ou "name:__custom__"
    pending = ctx.user_data.get(CTX_APK)

    if not pending or "img_filename" not in pending:
        await query.edit_message_text("❌ Sessão expirada. Use /upload novamente.")
        return ConversationHandler.END

    if data == "name:__custom__":
        ctx.user_data[CTX_APK]["waiting_custom_name"] = True
        await query.edit_message_text(
            "✏️ Digite o nome personalizado do app:"
        )
        return WAITING_IMAGE

    app_name = data.replace("name:", "", 1)
    await _finalize_upload(query, ctx, app_name)
    return ConversationHandler.END


# ──────────────────────────────────────────────
#  Texto livre: nome personalizado do app
# ──────────────────────────────────────────────

async def receive_custom_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    pending = ctx.user_data.get(CTX_APK, {})
    if not pending.get("waiting_custom_name"):
        return  # Não está esperando nome, ignora

    app_name = update.message.text.strip()
    if not app_name or len(app_name) > 60:
        await update.message.reply_text(
            "❌ Nome inválido. Use até 60 caracteres."
        )
        return WAITING_IMAGE

    await _finalize_upload(update, ctx, app_name)
    return ConversationHandler.END


# ──────────────────────────────────────────────
#  Finalizar upload: gerar token e enviar URL
# ──────────────────────────────────────────────

async def _finalize_upload(update_or_query, ctx: ContextTypes.DEFAULT_TYPE, app_name: str):
    pending = ctx.user_data.get(CTX_APK, {})
    apk_filename = pending.get("apk_filename")
    img_filename = pending.get("img_filename")

    if not apk_filename or not img_filename:
        msg = "❌ Dados incompletos. Use /upload novamente."
        if hasattr(update_or_query, "edit_message_text"):
            await update_or_query.edit_message_text(msg)
        else:
            await update_or_query.message.reply_text(msg)
        return

    # Gerar token HMAC 24h — SEM banco de dados
    token = generate_token(apk_filename, img_filename, app_name)
    lead_url = build_lead_url(BASE_URL, token)

    # Salvar no contexto para /newlink
    ctx.user_data["last_apk"]  = apk_filename
    ctx.user_data["last_img"]  = img_filename
    ctx.user_data["last_name"] = app_name

    success_text = (
        f"✅ *Link gerado com sucesso!*\n\n"
        f"📱 *App:* {app_name}\n"
        f"⏰ *Validade:* 24 horas\n\n"
        f"🔗 *URL para o lead:*\n"
        f"`{lead_url}`\n\n"
        f"📋 _Clique para copiar e enviar ao lead._\n\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🔐 Token assinado com HMAC-SHA256\n"
        f"🚫 Acesso direto ao APK bloqueado"
    )

    if hasattr(update_or_query, "edit_message_text"):
        await update_or_query.edit_message_text(success_text, parse_mode="Markdown")
    else:
        await update_or_query.message.reply_text(success_text, parse_mode="Markdown")

    log.info(f"Link gerado — app: {app_name} | apk: {apk_filename}")
    ctx.user_data.pop(CTX_APK, None)


# ──────────────────────────────────────────────
#  /newlink — novo link para último APK
# ──────────────────────────────────────────────

async def cmd_newlink(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await _auth_guard(update):
        return

    last_apk  = ctx.user_data.get("last_apk")
    last_img  = ctx.user_data.get("last_img")
    last_name = ctx.user_data.get("last_name")

    if not last_apk or not last_img:
        await update.message.reply_text(
            "❌ Nenhum APK carregado nesta sessão.\n"
            "Use /upload primeiro."
        )
        return

    token    = generate_token(last_apk, last_img, last_name or "App")
    lead_url = build_lead_url(BASE_URL, token)

    await update.message.reply_text(
        f"🔗 *Novo link gerado para:* {last_name}\n\n"
        f"`{lead_url}`\n\n"
        f"⏰ Válido por 24 horas.",
        parse_mode="Markdown",
    )


# ──────────────────────────────────────────────
#  /status
# ──────────────────────────────────────────────

async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not await _auth_guard(update):
        return

    last_apk  = ctx.user_data.get("last_apk")
    last_name = ctx.user_data.get("last_name", "N/A")

    if not last_apk:
        await update.message.reply_text(
            "ℹ️ Nenhum APK carregado nesta sessão.\n"
            "Use /upload para enviar um APK."
        )
        return

    apk_path = Path(UPLOADS_DIR) / last_apk
    size_str = (
        f"{apk_path.stat().st_size / (1024*1024):.1f}MB"
        if apk_path.exists() else "arquivo não encontrado"
    )

    await update.message.reply_text(
        f"📱 *Último APK carregado:*\n\n"
        f"• Nome: {last_name}\n"
        f"• Arquivo: `{last_apk}`\n"
        f"• Tamanho: {size_str}\n\n"
        "Use /newlink para gerar um novo link.",
        parse_mode="Markdown",
    )


# ──────────────────────────────────────────────
#  /cancel
# ──────────────────────────────────────────────

async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.pop(CTX_APK, None)
    await update.message.reply_text(
        "❌ Operação cancelada.\n"
        "Use /upload para iniciar um novo upload."
    )
    return ConversationHandler.END


# ──────────────────────────────────────────────
#  Mensagem genérica fora de conversa
# ──────────────────────────────────────────────

async def fallback_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Use /upload para enviar um APK ou /help para ajuda."
    )


# ──────────────────────────────────────────────
#  Main
# ──────────────────────────────────────────────

def main():
    os.makedirs(UPLOADS_DIR, exist_ok=True)

    app_bot = Application.builder().token(BOT_TOKEN).build()

    # ConversationHandler para upload
    upload_conv = ConversationHandler(
        entry_points=[CommandHandler("upload", cmd_upload)],
        states={
            WAITING_APK: [
                MessageHandler(filters.Document.ALL, receive_apk),
                CommandHandler("cancel", cmd_cancel),
            ],
            WAITING_IMAGE: [
                MessageHandler(filters.Document.ALL | filters.PHOTO, receive_image),
                CallbackQueryHandler(callback_app_name, pattern=r"^name:"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_custom_name),
                CommandHandler("cancel", cmd_cancel),
            ],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
        allow_reentry=True,
    )

    app_bot.add_handler(upload_conv)
    app_bot.add_handler(CommandHandler("start",   cmd_start))
    app_bot.add_handler(CommandHandler("help",    cmd_help))
    app_bot.add_handler(CommandHandler("newlink", cmd_newlink))
    app_bot.add_handler(CommandHandler("status",  cmd_status))
    app_bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, fallback_message))

    log.info("🤖 Bot iniciado. Aguardando mensagens...")
    app_bot.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()

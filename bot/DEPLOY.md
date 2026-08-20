# 🚀 Guia de Deploy — Railway.app (Gratuito)

## Passo 1 — Criar Token do Bot Telegram

1. Abra o Telegram → pesquise **@BotFather**
2. Envie `/newbot`
3. Escolha um nome (ex: `APK Distribuidor`)
4. Escolha um username (ex: `apk_distribuidor_bot`)
5. Copie o token: `7123456789:AAHxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`

---

## Passo 2 — Criar conta Railway.app

1. Acesse **https://railway.app**
2. Clique em **Login with GitHub** (cria conta grátis)
3. Ganhe **$5 de crédito/mês** ≈ 500h de uptime

---

## Passo 3 — Deploy do Bot + Servidor

### Opção A: Via GitHub (Recomendado)

1. Crie um repositório no GitHub
2. Coloque apenas a pasta `bot/` no repositório:
   ```
   bot/
   ├── config.py
   ├── token_engine.py
   ├── server.py
   ├── telegram_bot.py
   ├── start.py
   └── requirements.txt
   ```
3. No Railway: **New Project → Deploy from GitHub repo**
4. Selecione o repositório
5. Railway detecta `requirements.txt` automaticamente

### Opção B: Via Railway CLI

```bash
# Instalar CLI
npm install -g @railway/cli

# Login
railway login

# Na pasta bot/
cd d:\playstore\bot
railway init
railway up
```

---

## Passo 4 — Configurar Variáveis de Ambiente

No Railway → seu projeto → **Variables**, adicione:

| Variável | Valor | Descrição |
|---|---|---|
| `BOT_TOKEN` | `7123456:AAH...` | Token do @BotFather |
| `SECRET_KEY` | `uma_chave_aleatoria_longa_32chars` | Chave HMAC (gere uma aleatória) |
| `BASE_URL` | `https://seuapp.up.railway.app` | URL gerada pelo Railway |
| `ALLOWED_OPERATORS` | `123456789` | Seu Telegram user_id (use @userinfobot) |
| `PORT` | `5000` | Porta do servidor |
| `TOKEN_EXPIRY_SECONDS` | `86400` | 24 horas em segundos |

> **Para gerar SECRET_KEY**: abra Python e rode:
> ```python
> import secrets; print(secrets.token_hex(32))
> ```

---

## Passo 5 — Start Command

No Railway → Settings → **Start Command**:
```
python start.py
```

---

## Passo 6 — Pegar a URL pública

No Railway → seu projeto → **Settings → Networking**:
- Clique em **Generate Domain**
- Você receberá: `https://seuapp.up.railway.app`
- Coloque esse valor na variável `BASE_URL`

---

## Como Usar o Bot

### Comandos disponíveis
```
/start   → Boas-vindas
/upload  → Iniciar upload de APK
/newlink → Gerar novo link (mesmo APK, sem re-upload)
/status  → Ver APK atual
/help    → Ajuda
```

### Fluxo de upload
1. Envie `/upload`
2. Envie o arquivo `.apk` (como documento)
3. Envie a imagem do app (JPG/PNG/WEBP)
4. Escolha o nome do app (ou digita personalizado)
5. Receba a URL: `https://seuapp.up.railway.app/d/TOKEN`

---

## Como funciona a segurança

| Proteção | Como funciona |
|---|---|
| **HMAC-SHA256** | Impossível forjar token sem a SECRET_KEY |
| **Expiração 24h** | timestamp dentro do token, verificado no servidor |
| **Rate limit** | Máx 3 acessos por IP por hora por token |
| **Acesso direto bloqueado** | `.htaccess` na pasta APK |
| **Sem banco de dados** | Toda validação é feita matematicamente no token |

---

## Limites do Free Tier (Railway)

| Recurso | Limite |
|---|---|
| Uptime | ~500h/mês ($5 crédito) |
| RAM | 512MB |
| Storage | 1GB |
| Bandwidth | 100GB/mês |
| Sleep | Não dorme (always on) |

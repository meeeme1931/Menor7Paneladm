import os
import asyncio
import sqlite3
import secrets
import string
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timedelta, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, ContextTypes
)

DB_PATH = os.getenv("DB_PATH", "menor7.db")
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
SUPPORT_CONTACT = os.getenv("SUPPORT_CONTACT", "@tu_admin")

PLANS = {
    "1d": ("1 día", 1, 5.00),
    "1w": ("1 semana", 7, 12.00),
    "1m": ("1 mes", 30, 25.00),
}

BALANCE_PACKS = {
    "bal_5": ("Recarga $5.00", 5.00),
    "bal_10": ("Recarga $10.00", 10.00),
    "bal_25": ("Recarga $25.00", 25.00),
    "bal_50": ("Recarga $50.00", 50.00),
}


def start_keepalive_server():
    """Servidor HTTP mínimo para que Render y UptimeRobot mantengan vivo el servicio."""
    port = int(os.getenv("PORT", "10000"))

        class HealthHandler(BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"MENOR7 BOT OK")

        def log_message(self, format, *args):
            return

    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, balance REAL NOT NULL DEFAULT 0
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS licenses (
            license TEXT PRIMARY KEY, owner_id INTEGER NOT NULL,
            plan TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
            expires_at TEXT NOT NULL, paused_remaining INTEGER,
            device_id TEXT, created_at TEXT NOT NULL
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS purchases (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            license TEXT NOT NULL, amount REAL NOT NULL, created_at TEXT NOT NULL
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS topup_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            pack_label TEXT NOT NULL, amount REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL
        )""")


def ensure_user(user_id):
    with db() as con:
        con.execute("INSERT OR IGNORE INTO users(user_id, balance) VALUES (?, 0)", (user_id,))


def balance_of(user_id):
    ensure_user(user_id)
    with db() as con:
        row = con.execute("SELECT balance FROM users WHERE user_id=?", (user_id,)).fetchone()
        return float(row["balance"])


def make_key():
    alphabet = string.ascii_uppercase + string.digits
    parts = [''.join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3)]
    return "MENOR7-" + "-".join(parts)


def is_admin(user_id):
    return user_id in ADMIN_IDS


def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💰 Ver saldo", callback_data="balance"),
            InlineKeyboardButton("💳 Comprar saldo", callback_data="buy_balance"),
        ],
        [
            InlineKeyboardButton("🛒 Comprar key", callback_data="buy"),
            InlineKeyboardButton("📜 Mis keys", callback_data="purchases"),
        ],
        [
            InlineKeyboardButton("🚫 Cancelar key", callback_data="cancel_key_menu"),
            InlineKeyboardButton("✅ Activar key", callback_data="activate_key_menu"),
        ],
        [
            InlineKeyboardButton("🆘 Soporte", callback_data="support"),
        ],
    ])


def back_button():
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Volver al menú", callback_data="back_menu")]])


def key_status_change(key, activate, owner_only=None):
    with db() as con:
        query = "SELECT * FROM licenses WHERE license=?"
        params = [key]
        if owner_only is not None:
            query += " AND owner_id=?"
            params.append(owner_only)
        row = con.execute(query, params).fetchone()
        if not row:
            return "not_found"
        now = datetime.now(timezone.utc)
        if activate:
            if row["status"] in ("blocked", "cancelled"):
                remaining = row["paused_remaining"]
                if remaining is None or remaining <= 0:
                    return "expired"
                expires = (now + timedelta(seconds=remaining)).isoformat()
                con.execute(
                    "UPDATE licenses SET status='active', expires_at=?, paused_remaining=NULL WHERE license=?",
                    (expires, key)
                )
            else:
                con.execute("UPDATE licenses SET status='active' WHERE license=?", (key,))
        else:
            if row["status"] == "active":
                expires = datetime.fromisoformat(row["expires_at"])
                remaining = max(0, int((expires - now).total_seconds()))
                con.execute(
                    "UPDATE licenses SET status='cancelled', paused_remaining=? WHERE license=?",
                    (remaining, key)
                )
            elif row["status"] == "blocked":
                con.execute("UPDATE licenses SET status='cancelled' WHERE license=?", (key,))
            else:
                con.execute("UPDATE licenses SET status='cancelled' WHERE license=?", (key,))
        return "ok"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    ensure_user(uid)
    await update.message.reply_text(
        "🖤🧡 *MENOR7 PANEL*\nBienvenido. Selecciona una opción:",
        reply_markup=main_menu_keyboard(),
        parse_mode="Markdown"
    )


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data

    if data == "back_menu":
        await q.edit_message_text(
            "🖤🧡 *MENOR7 PANEL*\nBienvenido. Selecciona una opción:",
            reply_markup=main_menu_keyboard(),
            parse_mode="Markdown"
        )

    elif data == "balance":
        await q.edit_message_text(
            f"💰 *Tu saldo actual:* `${balance_of(uid):.2f}`",
            reply_markup=back_button(),
            parse_mode="Markdown"
        )

    elif data == "buy_balance":
        rows = [
            [InlineKeyboardButton(f"{label} — ${amount:.2f}", callback_data=f"topup:{code}")]
            for code, (label, amount) in BALANCE_PACKS.items()
        ]
        rows.append([InlineKeyboardButton("⬅️ Volver al menú", callback_data="back_menu")])
        await q.edit_message_text(
            "💳 *Comprar saldo*\nSelecciona un paquete para solicitar tu recarga:",
            reply_markup=InlineKeyboardMarkup(rows),
            parse_mode="Markdown"
        )

    elif data.startswith("topup:"):
        code = data.split(":", 1)[1]
        if code not in BALANCE_PACKS:
            return
        label, amount = BALANCE_PACKS[code]
        ensure_user(uid)
        now_iso = datetime.now(timezone.utc).isoformat()
        with db() as con:
            cur = con.execute(
                "INSERT INTO topup_requests(user_id, pack_label, amount, status, created_at) VALUES (?, ?, ?, 'pending', ?)",
                (uid, label, amount, now_iso)
            )
            req_id = cur.lastrowid

        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=(
                        f"📥 *Nueva solicitud de saldo #{req_id}*\n"
                        f"Usuario ID: `{uid}`\n"
                        f"Paquete: {label} (`${amount:.2f}`)\n"
                        f"Para aprobar: `/addbalance {uid} {amount:.2f}`"
                    ),
                    parse_mode="Markdown"
                )
            except Exception:
                pass

        await q.edit_message_text(
            f"📩 *Solicitud #{req_id} registrada*\n"
            f"Paquete: {label} (`${amount:.2f}`)\n\n"
            f"Completa el pago con soporte ({SUPPORT_CONTACT}) indicando tu ID `{uid}` y solicitud `#{req_id}`.",
            reply_markup=back_button(),
            parse_mode="Markdown"
        )

    elif data == "buy":
        rows = []
        for code, (label, days, price) in PLANS.items():
            rows.append([InlineKeyboardButton(
                f"{label} — ${price:.2f}", callback_data=f"purchase:{code}"
            )])
        rows.append([InlineKeyboardButton("⬅️ Volver al menú", callback_data="back_menu")])
        await q.edit_message_text(
            "🛒 *Comprar key*\nElige la duración:",
            reply_markup=InlineKeyboardMarkup(rows),
            parse_mode="Markdown"
        )

    elif data.startswith("purchase:"):
        code = data.split(":", 1)[1]
        if code not in PLANS:
            return
        label, days, price = PLANS[code]
        ensure_user(uid)
        with db() as con:
            row = con.execute("SELECT balance FROM users WHERE user_id=?", (uid,)).fetchone()
            if row["balance"] < price:
                await q.edit_message_text(
                    f"❌ Saldo insuficiente.\nPrecio: *${price:.2f}*\nTu saldo: *${row['balance']:.2f}*.\n"
                    f"Usa *Comprar saldo* o contacta a {SUPPORT_CONTACT}.",
                    reply_markup=back_button(),
                    parse_mode="Markdown"
                )
                return
            key = make_key()
            expiry = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
            now_iso = datetime.now(timezone.utc).isoformat()
            con.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (price, uid))
            con.execute("""INSERT INTO licenses
                (license, owner_id, plan, status, expires_at, created_at)
                VALUES (?, ?, ?, 'active', ?, ?)""",
                (key, uid, code, expiry, now_iso))
            con.execute(
                "INSERT INTO purchases(user_id, license, amount, created_at) VALUES (?, ?, ?, ?)",
                (uid, key, price, now_iso)
            )
        await q.edit_message_text(
            f"✅ *Compra realizada*\n\nTu key:\n`{key}`\n\n"
            f"Duración: {label}\nEstado: *ACTIVA*",
            reply_markup=back_button(),
            parse_mode="Markdown"
        )

    elif data == "purchases":
        with db() as con:
            rows = con.execute(
                "SELECT license, plan, status, expires_at FROM licenses WHERE owner_id=? ORDER BY created_at DESC LIMIT 10",
                (uid,)
            ).fetchall()
        if not rows:
            await q.edit_message_text("Todavía no tienes keys compradas.", reply_markup=back_button())
        else:
            lines = ["📜 *Tus keys:*"]
            for r in rows:
                plan_name = PLANS[r["plan"]][0] if r["plan"] in PLANS else r["plan"]
                lines.append(f"`{r['license']}` | {plan_name} | *{r['status'].upper()}*")
            await q.edit_message_text("\n".join(lines), reply_markup=back_button(), parse_mode="Markdown")

    elif data == "cancel_key_menu":
        with db() as con:
            rows = con.execute(
                "SELECT license, plan FROM licenses WHERE owner_id=? AND status='active' ORDER BY created_at DESC LIMIT 10",
                (uid,)
            ).fetchall()
        if not rows:
            await q.edit_message_text("No tienes keys activas para cancelar.", reply_markup=back_button())
            return
        kb = [
            [InlineKeyboardButton(f"🚫 {r['license']}", callback_data=f"cancel_key:{r['license']}")]
            for r in rows
        ]
        kb.append([InlineKeyboardButton("⬅️ Volver al menú", callback_data="back_menu")])
        await q.edit_message_text(
            "Selecciona la key que deseas *cancelar* (su tiempo restante se guardará):",
            reply_markup=InlineKeyboardMarkup(kb),
            parse_mode="Markdown"
        )

    elif data.startswith("cancel_key:"):
        key = data.split(":", 1)[1].upper()
        res = key_status_change(key, activate=False, owner_only=uid)
        msg = "🚫 Key cancelada. El tiempo restante quedó guardado." if res == "ok" else "No se pudo cancelar la key."
        await q.edit_message_text(msg, reply_markup=back_button())

    elif data == "activate_key_menu":
        with db() as con:
            rows = con.execute(
                "SELECT license, status FROM licenses WHERE owner_id=? AND status IN ('cancelled', 'blocked') ORDER BY created_at DESC LIMIT 10",
                (uid,)
            ).fetchall()
        if not rows:
            await q.edit_message_text("No tienes keys inactivas para reactivar.", reply_markup=back_button())
            return
        kb = [
            [InlineKeyboardButton(f"✅ {r['license']}", callback_data=f"activate_key:{r['license']}")]
            for r in rows
        ]
        kb.append([InlineKeyboardButton("⬅️ Volver al menú", callback_data="back_menu")])
        await q.edit_message_text(
            "Selecciona la key que deseas *activar*:",
            reply_markup=InlineKeyboardMarkup(kb),
            parse_mode="Markdown"
        )

    elif data.startswith("activate_key:"):
        key = data.split(":", 1)[1].upper()
        res = key_status_change(key, activate=True, owner_only=uid)
        msgs = {
            "ok": "✅ Key activada. El tiempo continúa desde donde quedó.",
            "expired": "❌ Esta key ya no tiene tiempo disponible.",
            "not_found": "No se encontró la key.",
        }
        await q.edit_message_text(msgs.get(res, "No se pudo activar la key."), reply_markup=back_button())

    elif data == "support":
        await q.edit_message_text(
            f"🆘 Para soporte o recargas, contacta a: *{SUPPORT_CONTACT}*\nTu ID de Telegram es: `{uid}`",
            reply_markup=back_button(),
            parse_mode="Markdown"
        )


async def ver_saldo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    await update.message.reply_text(f"💰 Tu saldo actual: ${balance_of(uid):.2f}")


async def cancelar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not context.args:
        await update.message.reply_text("Uso: /cancelar KEY")
        return
    res = key_status_change(context.args[0].upper(), activate=False, owner_only=uid)
    await update.message.reply_text(
        "🚫 Key cancelada. El tiempo restante quedó guardado." if res == "ok" else "No se encontró la key o no te pertenece."
    )


async def activar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not context.args:
        await update.message.reply_text("Uso: /activar KEY")
        return
    res = key_status_change(context.args[0].upper(), activate=True, owner_only=uid)
    msgs = {
        "ok": "✅ Key activada. El tiempo continúa desde donde quedó.",
        "expired": "❌ La key ya no tiene tiempo disponible.",
        "not_found": "No se encontró la key o no te pertenece.",
    }
    await update.message.reply_text(msgs.get(res, "No se pudo activar."))


async def admin_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        "Comandos de administrador:\n"
        "/addbalance USER_ID MONTO\n"
        "/removebalance USER_ID MONTO\n"
        "/balance USER_ID\n"
        "/block KEY\n"
        "/activate KEY\n"
        "/keyinfo KEY\n"
        "/setprice 1d|1w|1m MONTO\n\n"
        "El USER_ID es el número de Telegram, no el @usuario."
    )


async def addbalance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid, amount = int(context.args[0]), float(context.args[1])
        if amount <= 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Uso: /addbalance USER_ID MONTO")
        return
    ensure_user(uid)
    with db() as con:
        con.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (amount, uid))
    await update.message.reply_text(f"Saldo agregado. Nuevo saldo: ${balance_of(uid):.2f}")


async def removebalance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid, amount = int(context.args[0]), float(context.args[1])
        if amount <= 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Uso: /removebalance USER_ID MONTO")
        return
    ensure_user(uid)
    with db() as con:
        con.execute("UPDATE users SET balance=MAX(0, balance-?) WHERE user_id=?", (amount, uid))
    await update.message.reply_text(f"Saldo actualizado: ${balance_of(uid):.2f}")


async def admin_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    try:
        uid = int(context.args[0])
    except Exception:
        await update.message.reply_text("Uso: /balance USER_ID")
        return
    await update.message.reply_text(f"Saldo de {uid}: ${balance_of(uid):.2f}")


async def block_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Uso: /block KEY")
        return
    result = key_status_change(context.args[0].upper(), False)
    await update.message.reply_text("🔒 Key bloqueada. El tiempo queda pausado." if result == "ok" else "No se encontró la key.")


async def activate_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Uso: /activate KEY")
        return
    result = key_status_change(context.args[0].upper(), True)
    messages = {
        "ok": "🔓 Key activada. El tiempo continúa desde donde quedó.",
        "not_found": "No se encontró la key.",
        "expired": "La key ya no tiene tiempo disponible.",
    }
    await update.message.reply_text(messages.get(result, "No se pudo activar."))


async def keyinfo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Uso: /keyinfo KEY")
        return
    with db() as con:
        r = con.execute("SELECT * FROM licenses WHERE license=?", (context.args[0].upper(),)).fetchone()
    if not r:
        await update.message.reply_text("Key no encontrada.")
        return
    plan_name = PLANS[r["plan"]][0] if r["plan"] in PLANS else r["plan"]
    await update.message.reply_text(
        f"Key: {r['license']}\nUsuario: {r['owner_id']}\n"
        f"Plan: {plan_name}\nEstado: {r['status'].upper()}\n"
        f"Vence: {r['expires_at']}"
    )


async def setprice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    try:
        code, price = context.args[0], float(context.args[1])
        if code not in PLANS or price < 0:
            raise ValueError()
    except Exception:
        await update.message.reply_text("Uso: /setprice 1d|1w|1m MONTO")
        return
    label, days, _ = PLANS[code]
    PLANS[code] = (label, days, price)
    await update.message.reply_text(f"Precio actualizado: {label} = ${price:.2f}")


def main():
    if not BOT_TOKEN or not ADMIN_IDS:
        raise SystemExit("Configura BOT_TOKEN y ADMIN_IDS en las variables de entorno / .env.")
    start_keepalive_server()
    init_db()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("saldo", ver_saldo_cmd))
    app.add_handler(CommandHandler("cancelar", cancelar_cmd))
    app.add_handler(CommandHandler("activar", activar_cmd))
    app.add_handler(CallbackQueryHandler(menu_callback))
    app.add_handler(CommandHandler("admin", admin_help))
    app.add_handler(CommandHandler("addbalance", addbalance))
    app.add_handler(CommandHandler("removebalance", removebalance))
    app.add_handler(CommandHandler("balance", admin_balance))
    app.add_handler(CommandHandler("block", block_key))
    app.add_handler(CommandHandler("activate", activate_key))
    app.add_handler(CommandHandler("keyinfo", keyinfo))
    app.add_handler(CommandHandler("setprice", setprice))
    app.run_polling()


if __name__ == "__main__":
    main()

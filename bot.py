#!/usr/bin/env python3
"""
BOT DE TELEGRAM - SUKUNA CHK
Versión 41.1 - Amazon Cookie (España + Dirección USA + Captcha Interactivo)
"""

import re
import random
import time
import json
import sqlite3
import os
import subprocess
import shutil
import threading
import asyncio
import requests
import phonenumbers
import string
from collections import defaultdict
from phonenumbers import geocoder, carrier
from datetime import datetime, timedelta
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, InputFile
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
from telegram.request import HTTPXRequest

# --- LIBRERÍAS EXTRA ---
try:
    from tempnumber import TempNumberClient
    SMS_DISPONIBLE = True
except ImportError:
    SMS_DISPONIBLE = False

try:
    import ignorant
    IGNORANT_DISPONIBLE = True
except ImportError:
    IGNORANT_DISPONIBLE = False

try:
    from PIL import Image
    from PIL.ExifTags import TAGS, GPSTAGS
    PIL_DISPONIBLE = True
except ImportError:
    PIL_DISPONIBLE = False

# ============ CONFIGURACIÓN ============
TOKEN = os.environ.get("TELEGRAM_TOKEN")
if not TOKEN: raise ValueError("❌ Falta TELEGRAM_TOKEN en Render")

START_IMAGE = "https://i.imgur.com/RHvnM05.jpg"
OWNER_ID = 6073662581
ADMIN_IDS = [6073662581]

SCAM_USER = os.environ.get("SCAMALYTICS_USER")
SCAM_KEY = os.environ.get("SCAMALYTICS_KEY")
SCAM_HOST = os.environ.get("SCAMALYTICS_HOST", "api12.scamalytics.com")

ultimo_gen = {}
ultima_dir = {}
NOMBRE_BOT = "Sukuna Chk"

# ============ COLA DE DESCARGAS ============
cola_descargas = asyncio.Queue()
archivos_audio = {}

# ============ CACHÉ SMS ============
cache_sms = {}
CACHE_TTL = 600

# ============ CAPTCHA GLOBAL ============
captchas_pendientes = {}

# ============ SERVIDOR WEB ============
web_app = Flask(__name__)

@web_app.route('/')
def health_check(): return "Bot funcionando correctamente", 200

def run_web_server():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port)

# ============ BASE DE DATOS ============
def init_db():
    try:
        conn = sqlite3.connect('bot_stats.db')
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS usuarios (
                        id INTEGER PRIMARY KEY, nombre TEXT, username TEXT,
                        fecha_registro TEXT, es_vip INTEGER DEFAULT 0, esta_baneado INTEGER DEFAULT 0,
                        crds_usadas INTEGER DEFAULT 0, fecha_expiracion TEXT DEFAULT 'N/A',
                        creditos INTEGER DEFAULT 0, ultimo_diario TEXT DEFAULT 'N/A')''')
        c.execute('''CREATE TABLE IF NOT EXISTS lives_guardadas (id INTEGER PRIMARY KEY AUTOINCREMENT, tarjeta TEXT, usuario_id INTEGER, fecha TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS config (clave TEXT PRIMARY KEY, valor TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS rate_limit (usuario_id INTEGER, timestamp REAL)''')
        c.execute('''CREATE TABLE IF NOT EXISTS bin_cache (bin TEXT PRIMARY KEY, info TEXT, fecha_actualizacion TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS numeros_usados (numero TEXT PRIMARY KEY, fecha TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS sms_limpios (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        numero TEXT,
                        pais TEXT,
                        plataforma TEXT,
                        fecha_recoleccion TEXT,
                        reportado INTEGER DEFAULT 0)''')
        conn.commit()
    except Exception as e: print(f"Error DB: {e}")
    finally:
        if 'conn' in locals(): conn.close()

def obtener_nombre():
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT valor FROM config WHERE clave = 'nombre_bot'"); res = c.fetchone()
        return res[0] if res else "Sukuna Chk"
    except: return "Sukuna Chk"
    finally:
        if 'conn' in locals(): conn.close()

def guardar_nombre(nombre):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("INSERT OR REPLACE INTO config (clave, valor) VALUES ('nombre_bot', ?)", (nombre,)); conn.commit()
    except: pass
    finally:
        if 'conn' in locals(): conn.close()

def es_owner(uid): return uid == OWNER_ID
def es_admin(uid): return uid in ADMIN_IDS or es_owner(uid)

def es_vip(uid):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT es_vip FROM usuarios WHERE id = ?", (uid,)); res = c.fetchone()
        return res and res[0] == 1
    except: return False
    finally:
        if 'conn' in locals(): conn.close()

def esta_baneado(uid):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT esta_baneado FROM usuarios WHERE id = ?", (uid,)); res = c.fetchone()
        return res and res[0] == 1
    except: return False
    finally:
        if 'conn' in locals(): conn.close()

def banear_usuario(uid, estado):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("UPDATE usuarios SET esta_baneado = ? WHERE id = ?", (estado, uid)); conn.commit()
        return True
    except: return False
    finally:
        if 'conn' in locals(): conn.close()

def obtener_usuario(uid):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT id, nombre, username, es_vip, esta_baneado, crds_usadas, fecha_expiracion, creditos, ultimo_diario FROM usuarios WHERE id = ?", (uid,))
        return c.fetchone()
    except: return None
    finally:
        if 'conn' in locals(): conn.close()

def registrar_usuario(uid, nombre, username):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT id FROM usuarios WHERE id = ?", (uid,))
        if not c.fetchone():
            exp = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
            c.execute("INSERT INTO usuarios (id, nombre, username, fecha_registro, fecha_expiracion) VALUES (?, ?, ?, ?, ?)", (uid, nombre, username, datetime.now().isoformat(), exp))
            conn.commit()
    except: pass
    finally:
        if 'conn' in locals(): conn.close()

def cambiar_vip(uid, estado):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        if estado == 1:
            exp = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
            c.execute("UPDATE usuarios SET es_vip = 1, fecha_expiracion = ? WHERE id = ?", (exp, uid))
        else: c.execute("UPDATE usuarios SET es_vip = 0 WHERE id = ?", (uid,))
        conn.commit()
    except: pass
    finally:
        if 'conn' in locals(): conn.close()

def agregar_creditos(uid, cantidad):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("UPDATE usuarios SET creditos = creditos + ? WHERE id = ?", (cantidad, uid)); conn.commit()
    except: pass
    finally:
        if 'conn' in locals(): conn.close()

def quitar_creditos(uid, cantidad):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("UPDATE usuarios SET creditos = creditos - ? WHERE id = ?", (cantidad, uid)); conn.commit()
    except: pass
    finally:
        if 'conn' in locals(): conn.close()

def guardar_live(tarjeta, usuario_id):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("INSERT INTO lives_guardadas (tarjeta, usuario_id, fecha) VALUES (?, ?, ?)", (tarjeta, usuario_id, datetime.now().isoformat())); conn.commit()
    except: pass
    finally:
        if 'conn' in locals(): conn.close()

def obtener_lives(usuario_id):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT tarjeta FROM lives_guardadas WHERE usuario_id = ?", (usuario_id,)); return c.fetchall()
    except: return []
    finally:
        if 'conn' in locals(): conn.close()

# ============ NÚMEROS USADOS DB ============
def numero_ya_usado(numero):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT numero FROM numeros_usados WHERE numero = ?", (numero,)); return c.fetchone() is not None
    except: return False
    finally:
        if 'conn' in locals(): conn.close()

def guardar_numero_usado(numero):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("INSERT OR IGNORE INTO numeros_usados (numero, fecha) VALUES (?, ?)", (numero, datetime.now().isoformat())); conn.commit()
    except: pass
    finally:
        if 'conn' in locals(): conn.close()

# ============ CACHÉ BIN ============
def consultar_bin(bin_number):
    bin_number = re.sub(r'\D', '', bin_number)[:6]
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT info, fecha_actualizacion FROM bin_cache WHERE bin = ?", (bin_number,))
        resultado = c.fetchone()
        if resultado:
            info_json, fecha = resultado
            if (datetime.now() - datetime.fromisoformat(fecha)).days < 7:
                return json.loads(info_json)

        response = requests.get(f"https://lookup.binlist.net/{bin_number}", timeout=5)
        if response.status_code == 200:
            data = response.json()
            info = {
                'scheme': data.get('scheme', 'N/A'), 'type': data.get('type', 'N/A'),
                'brand': data.get('brand', 'N/A'), 'bank': data.get('bank', {}).get('name', 'N/A'),
                'country': data.get('country', {}).get('name', 'N/A'), 'emoji': data.get('country', {}).get('emoji', '🏳️')
            }
            c.execute("INSERT OR REPLACE INTO bin_cache (bin, info, fecha_actualizacion) VALUES (?, ?, ?)", (bin_number, json.dumps(info), datetime.now().isoformat()))
            conn.commit(); return info
        return None
    except: return None
    finally:
        if 'conn' in locals(): conn.close()

# ============ ANTI-SPAM ============
def check_rate_limit(usuario_id, limite=10):
    if usuario_id == OWNER_ID: return True
    ahora = time.time()
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("DELETE FROM rate_limit WHERE timestamp < ?", (ahora - 60,))
        c.execute("SELECT COUNT(*) FROM rate_limit WHERE usuario_id = ?", (usuario_id,))
        if c.fetchone()[0] >= limite: return False
        c.execute("INSERT INTO rate_limit (usuario_id, timestamp) VALUES (?, ?)", (usuario_id, ahora))
        conn.commit(); return True
    except: return True
    finally:
        if 'conn' in locals(): conn.close()

# ============ LÓGICA CC ============
def limpiar_numero(card): return re.sub(r'\D', '', card)

def luhn_check(card):
    card = re.sub(r'\D', '', card)
    if not card.isdigit() or len(card) < 13: return False
    total = 0
    for i, digit in enumerate(card[::-1]):
        n = int(digit)
        if i % 2 == 1:
            n *= 2
            if n > 9: n -= 9
        total += n
    return total % 10 == 0

def detectar_tipo(card):
    card = re.sub(r'\D', '', card)
    if card.startswith('4'): return "VISA"
    if card.startswith(('51','52','53','54','55')): return "MASTERCARD"
    if card.startswith(('34','37')): return "AMEX"
    if card.startswith('6'): return "DISCOVER"
    return "DESCONOCIDO"

def generar_tarjetas(cant, bin_p, mes, año, cvv):
    res = []
    for _ in range(cant):
        m = mes.zfill(2) if mes and mes.isdigit() else str(random.randint(1, 12)).zfill(2)
        a = año if año and año.isdigit() else str(random.randint(25, 30))
        c_v = cvv.zfill(3) if cvv and cvv.lower() != 'rnd' and cvv.isdigit() else str(random.randint(100, 999))
        if 'x' in bin_p:
            n = bin_p
            for _ in range(n.count('x')): n = n.replace('x', str(random.randint(0, 9)), 1)
        else:
            n = bin_p + ''.join(str(random.randint(0, 9)) for _ in range(16 - len(bin_p))) if len(bin_p) < 16 else bin_p[:16]
        total = sum((int(d) * 2 - 9 if int(d)*2 > 9 else int(d)*2) if i%2==1 else int(d) for i,d in enumerate(n[::-1]))
        n = n[:-1] + str((10 - (total % 10)) % 10)
        res.append(f"{n}|{m}|{a}|{c_v}")
    return res

def get_rango(user_id, nombre):
    if es_owner(user_id): return f"👑 {nombre} » OWNER"
    if es_admin(user_id): return f"🛡️ {nombre} » ADMIN"
    if es_vip(user_id): return f"⭐ {nombre} » PREMIUM"
    return f"👤 {nombre} » FREE"

# ============ SISTEMA DE SMS ============
sesiones_sms = {}

PLATAFORMAS_PATRONES = {
    "Amazon":    r"amazon|amzn",
    "WhatsApp":  r"whatsapp|wa\.me|whats",
    "Telegram":  r"telegram",
    "Google":    r"google|g-?code|gmail",
    "Instagram": r"instagram|ig\b",
    "Facebook":  r"facebook|fb-|meta",
    "Twitter/X": r"twitter|\bx\.com\b|tweet",
    "TikTok":    r"tiktok",
    "Discord":   r"discord",
    "Netflix":   r"netflix",
}

PLATAFORMAS = {nombre: nombre for nombre in PLATAFORMAS_PATRONES}

def _extraer_numero(item):
    if isinstance(item, dict): return item.get("ToNumber") or item.get("number") or item.get("phone")
    if isinstance(item, str): return item
    return None

def _sms_coincide_plataforma(msg, plataforma):
    patron = PLATAFORMAS_PATRONES.get(plataforma)
    if not patron: return True
    remitente = str(msg.get("FromNumber", "") or "").lower()
    cuerpo = str(msg.get("Messagebody", "") or "").lower()
    return bool(re.search(patron, remitente, re.I) or re.search(patron, cuerpo, re.I))

async def verificar_red_ignorant(numero_completo, plataforma):
    if not IGNORANT_DISPONIBLE: return False
    plataformas_soportadas = ["Amazon", "Instagram"] 
    if plataforma not in plataformas_soportadas: return False
    
    numero_limpio = re.sub(r'\D', '', numero_completo)
    if numero_limpio.startswith('1') and len(numero_limpio) == 11:
        country_code, phone = "1", numero_limpio[1:]
    else:
        country_code, phone = numero_limpio[:2], numero_limpio[2:]
    
    try:
        loop = asyncio.get_running_loop()
        def run_ignorant():
            try:
                resultado = subprocess.run(
                    ["ignorant", country_code, phone, "--only-used", "--no-color", "--no-clear"],
                    capture_output=True, text=True, timeout=20
                )
                return plataforma.lower() in resultado.stdout.lower()
            except: return False
        return await loop.run_in_executor(None, run_ignorant)
    except: return False

async def sms_menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not SMS_DISPONIBLE: return await update.message.reply_text("❌ El servicio de SMS no está disponible.")

    sesion_previa = sesiones_sms.pop(user.id, None)
    if sesion_previa and sesion_previa.get("task"): sesion_previa["task"].cancel()

    keyboard, row = [], []
    for nombre in PLATAFORMAS:
        row.append(InlineKeyboardButton(nombre, callback_data=f"sms_plat_{nombre}"))
        if len(row) == 2: keyboard.append(row); row = []
    if row: keyboard.append(row)
    keyboard.append([InlineKeyboardButton("❌ Cerrar", callback_data="sms_close")])

    await update.message.reply_text(
        f"📱 <b>{NOMBRE_BOT} | SMS Virtual</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ Selecciona la plataforma:",
        reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML'
    )

async def sms_platform_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    plataforma = query.data.replace("sms_plat_", "")
    if plataforma not in PLATAFORMAS_PATRONES: return await query.edit_message_text("❌ Plataforma inválida.")
    context.user_data['sms_plataforma'] = plataforma

    cache_key = f"{plataforma}_paises"
    if cache_key in cache_sms and (time.time() - cache_sms[cache_key]['timestamp'] < CACHE_TTL):
        paises_disponibles = cache_sms[cache_key]['data']
    else:
        await query.edit_message_text(f"⏳ Buscando países y verificando historial (solo 3 números por país)...")
        try:
            client = TempNumberClient()
            paises_comunes = ["United States", "United Kingdom", "Canada", "France", "Germany", "Netherlands", "Sweden"]
            paises_disponibles = []
            loop = asyncio.get_running_loop()

            def obtener_y_filtrar_pais(pais):
                try:
                    numeros = client.get_numbers(country_name=pais) or []
                    if not numeros: return pais, 0
                    
                    numeros_limpios = 0
                    for item in numeros[:3]:
                        num = _extraer_numero(item)
                        if not num: continue
                        if numero_ya_usado(num): continue
                        
                        try:
                            historial = client.get_messages(num) or []
                            if any(_sms_coincide_plataforma(m, plataforma) for m in historial):
                                continue
                            numeros_limpios += 1
                        except: pass
                    
                    return pais, numeros_limpios
                except: return pais, 0

            tareas = [loop.run_in_executor(None, obtener_y_filtrar_pais, p) for p in paises_comunes]
            resultados = await asyncio.gather(*tareas, return_exceptions=True)

            for res in resultados:
                if not isinstance(res, Exception):
                    pais, cant_limpios = res
                    if cant_limpios > 0: paises_disponibles.append((pais, cant_limpios))

            cache_sms[cache_key] = {'data': paises_disponibles, 'timestamp': time.time()}

        except Exception as e: 
            return await query.edit_message_text(f"❌ Error al buscar países: {e}")

    if not paises_disponibles:
        return await query.edit_message_text(f"❌ No hay números limpios disponibles para {plataforma}. Intenta otra.")

    keyboard, row = [], []
    for pais, cant in paises_disponibles:
        row.append(InlineKeyboardButton(f"{pais} ({cant})", callback_data=f"sms_pais_{pais}"))
        if len(row) == 2: keyboard.append(row); row = []
    if row: keyboard.append(row)
    keyboard.append([InlineKeyboardButton("🔙 Volver", callback_data="sms_back")])

    await query.edit_message_text(
        f"🌍 <b>{NOMBRE_BOT} | Países (Limpios para {plataforma})</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ Selecciona un país:",
        reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML'
    )

async def sms_country_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user = query.from_user
    pais = query.data.replace("sms_pais_", "")
    plataforma = context.user_data.get('sms_plataforma', 'Desconocida')

    sesion = sesiones_sms.get(user.id)
    if sesion and sesion.get("task") and not sesion["task"].done():
        return await query.edit_message_text("⏳ Ya tienes una escucha activa. Usa /sms para cancelarla.")

    await query.edit_message_text(f"⏳ Obteniendo el mejor número para {plataforma} en {pais}...")
    try:
        client = TempNumberClient()
        loop = asyncio.get_running_loop()
        
        def fetch_numeros():
            try: return client.get_numbers(country_name=pais) or []
            except: return []

        numeros = await loop.run_in_executor(None, fetch_numeros)
        if not numeros: return await query.edit_message_text("❌ No se pudo obtener número. Intenta de nuevo.")

        numero_elegido = None
        intentos = 0
        max_intentos = 15

        for item in numeros:
            if intentos >= max_intentos: break
            temp_num = _extraer_numero(item)
            if not temp_num or numero_ya_usado(temp_num): continue
            
            try:
                historial = await loop.run_in_executor(None, client.get_messages, temp_num) or []
                if any(_sms_coincide_plataforma(m, plataforma) for m in historial):
                    guardar_numero_usado(temp_num)
                    intentos += 1
                    continue 
            except: 
                intentos += 1
                continue
            
            if plataforma in ["Amazon", "Instagram"]:
                await query.edit_message_text(f"⏳ Verificando si el número ya tiene cuenta de {plataforma}... (intento {intentos+1})")
                if await verificar_red_ignorant(temp_num, plataforma):
                    guardar_numero_usado(temp_num)
                    intentos += 1
                    continue
            
            numero_elegido = temp_num
            break

        if not numero_elegido:
            return await query.edit_message_text(
                f"⚠️ No se encontraron números limpios para {plataforma} en {pais}.\n"
                f"Intenta con otro país o plataforma."
            )

        guardar_numero_usado(numero_elegido)
        tiempo_inicio = time.time()

        texto = (
            f"📱 <b>{NOMBRE_BOT} | Número Asignado</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n➤ <b>País:</b> {pais}\n"
            f"➤ <b>Número:</b> <code>{numero_elegido}</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ Úsalo en <b>{plataforma}</b>.\n"
            f"➤ <b>El bot está escuchando (3 min)...</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"⚠️ <i>Solo se enviarán SMS nuevos.</i>"
        )
        
        pais_encoded = pais.replace(' ', '_')
        kb = [[InlineKeyboardButton("🔄 Reactivar Número", callback_data=f"reactivar_{numero_elegido}_{plataforma}_{pais_encoded}")]]
        
        await query.edit_message_text(texto, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')

        task = asyncio.create_task(escuchar_sms(update, context, numero_elegido, plataforma, pais, tiempo_inicio, user.id))
        sesiones_sms[user.id] = {"pais": pais, "numero": numero_elegido, "task": task, "chat_id": update.effective_chat.id}
        task.add_done_callback(lambda _t, uid=user.id: sesiones_sms.pop(uid, None))
    except Exception as e: await query.edit_message_text(f"❌ Error: {e}")

async def escuchar_sms(update, context, numero, plataforma, pais, tiempo_inicio, user_id):
    chat_id = update.effective_chat.id
    client = TempNumberClient()
    loop = asyncio.get_running_loop()
    inicio_escucha = time.time()
    mensajes_enviados = set()

    while time.time() - inicio_escucha < 180:
        sesion = sesiones_sms.get(user_id)
        if not sesion or sesion.get("task") is not asyncio.current_task(): break

        try:
            def fetch_msgs(): 
                try: return client.get_messages(numero) or []
                except: return []
            
            for m in await loop.run_in_executor(None, fetch_msgs):
                if not _sms_coincide_plataforma(m, plataforma): continue
                remitente, cuerpo = str(m.get("FromNumber", "Desc")), str(m.get("Messagebody", ""))
                msg_id = f"{remitente}|{cuerpo}"
                if msg_id in mensajes_enviados: continue

                es_nuevo = True
                for campo in ("ReceivedTime", "receivedAt", "timestamp", "date"):
                    val = m.get(campo)
                    if val is None: continue
                    try:
                        if isinstance(val, (int, float)):
                            ts = float(val) if float(val) < 1e12 else float(val)/1000.0
                            if ts < (tiempo_inicio - 10): es_nuevo = False 
                            break
                        if datetime.fromisoformat(str(val).replace("Z", "+00:00")).timestamp() < (tiempo_inicio - 10):
                            es_nuevo = False
                        break
                    except: continue

                if not es_nuevo:
                    mensajes_enviados.add(msg_id); continue

                otp = re.search(r"\b(\d{4,8})\b", cuerpo)
                otp_txt = f"\n➤ <b>OTP:</b> <code>{otp.group(1)}</code>" if otp else ""

                texto_alerta = (
                    f"🔔 <b>¡SMS Recibido!</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                    f"➤ <b>Plataforma:</b> {plataforma}\n➤ <b>De:</b> {remitente}\n"
                    f"➤ <b>Mensaje:</b> <code>{cuerpo}</code>{otp_txt}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>"
                )
                try:
                    await context.bot.send_message(chat_id=chat_id, text=texto_alerta, parse_mode='HTML')
                    mensajes_enviados.add(msg_id)
                except: pass
        except Exception as e: print(f"Error escucha SMS: {e}")
        await asyncio.sleep(8)

    if sesiones_sms.get(user_id, {}).get("numero") == numero:
        try:
            pais_encoded = pais.replace(' ', '_')
            kb = [[InlineKeyboardButton("🔄 Seguir Escuchando", callback_data=f"reactivar_{numero}_{plataforma}_{pais_encoded}")]]
            await context.bot.send_message(
                chat_id=chat_id, 
                text=f"⏳ <b>Tiempo de escucha agotado (3 min)</b>\nNo llegaron SMS nuevos para <code>{numero}</code>.\n\nPuedes pulsar el botón para escuchar 3 minutos más.", 
                reply_markup=InlineKeyboardMarkup(kb),
                parse_mode='HTML'
            )
        except: pass

# ============ NUEVOS COMANDOS DE CONSULTA SMS ============
async def sms_nuevos_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not es_owner(user.id): return await update.message.reply_text("❌ Solo el Owner puede usar este comando.")
    
    conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
    c.execute("SELECT numero, pais, plataforma FROM sms_limpios WHERE reportado = 0")
    rows = c.fetchall(); conn.close()
    
    if not rows:
        return await update.message.reply_text("📭 No hay números nuevos recolectados en la última hora.")
        
    agrupados = defaultdict(list)
    for num, pais, plat in rows:
        agrupados[plat].append((num, pais))
        
    texto = f"📱 <b>{NOMBRE_BOT} | Números Recolectados (Última Hora)</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
    for plat, nums in agrupados.items():
        texto += f"🛒 <b>{plat}</b>\n"
        for n, p in nums:
            texto += f"  ➤ `{n}` ({p})\n"
    texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n⏳ <b>Total:</b> {len(rows)} números limpios."
    
    await update.message.reply_text(texto, parse_mode='HTML')

async def sms_todos_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not es_owner(user.id): return await update.message.reply_text("❌ Solo el Owner puede usar este comando.")
    
    conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
    c.execute("SELECT numero, pais, plataforma FROM sms_limpios")
    rows = c.fetchall(); conn.close()
    
    if not rows:
        return await update.message.reply_text("📭 No hay números guardados en la base de datos.")
        
    agrupados = defaultdict(list)
    for num, pais, plat in rows:
        agrupados[plat].append((num, pais))
        
    texto = f"📊 <b>{NOMBRE_BOT} | Todos los Números Limpios</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
    for plat, nums in agrupados.items():
        texto += f"🛒 <b>{plat}</b>\n"
        for n, p in nums:
            texto += f"  ➤ `{n}` ({p})\n"
    texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n✅ <b>Total acumulado:</b> {len(rows)} números."
    
    await update.message.reply_text(texto, parse_mode='HTML')

# ============ MONITOR DE NÚMEROS (RECOLECCIÓN HORARIA) ============
async def monitor_nuevos_numeros(app):
    await asyncio.sleep(10) 
    ultimo_reporte = time.time()
    
    while True:
        try:
            print("🔍 Recolectando números nuevos...")
            client = TempNumberClient()
            loop = asyncio.get_running_loop()
            
            paises = ["United States", "United Kingdom", "Canada"]
            plataformas = ["Amazon", "Instagram"] 
            
            conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
            
            for pais in paises:
                for plataforma in plataformas:
                    def revisar():
                        try:
                            nums = client.get_numbers(country_name=pais) or []
                            encontrados = []
                            for item in nums[:5]:
                                num = _extraer_numero(item)
                                if not num or numero_ya_usado(num): continue
                                
                                try:
                                    hist = client.get_messages(num) or []
                                    tiene_historial = False
                                    for p in PLATAFORMAS_PATRONES:
                                        if any(_sms_coincide_plataforma(m, p) for m in hist):
                                            tiene_historial = True
                                            break
                                    
                                    if not tiene_historial:
                                        encontrados.append(num)
                                except: pass
                            return encontrados
                        except: return []
                    
                    limpios = await loop.run_in_executor(None, revisar)
                    
                    for num in limpios:
                        c.execute("SELECT id FROM sms_limpios WHERE numero = ?", (num,))
                        if not c.fetchone():
                            c.execute("INSERT INTO sms_limpios (numero, pais, plataforma, fecha_recoleccion, reportado) VALUES (?, ?, ?, ?, 0)", 
                                      (num, pais, plataforma, datetime.now().isoformat()))
                            guardar_numero_usado(num) 
            
            conn.commit()
            
            if time.time() - ultimo_reporte >= 3600:
                c.execute("SELECT pais, plataforma, numero FROM sms_limpios WHERE reportado = 0")
                nuevos = c.fetchall()
                
                if nuevos:
                    resumen = defaultdict(int)
                    listado = defaultdict(list)
                    for p, plat, n in nuevos:
                        resumen[p] += 1
                        listado[plat].append((n, p))
                    
                    texto = f"🔔 <b>Reporte Horario de Números Nuevos</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                    for p, cant in resumen.items():
                        texto += f"🌍 {p} | Nuevos: {cant}\n"
                    texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                    
                    for plat, nums in listado.items():
                        texto += f"✅ <b>Limpios para {plat}:</b>\n"
                        for n, p in nums[:10]:
                            texto += f"`{n}` ({p})\n"
                        if len(nums) > 10:
                            texto += f"... y {len(nums)-10} más.\n"
                        texto += "\n"
                    
                    texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n💡 <i>Usa /sms_todos para ver el historial completo.</i>"
                    
                    try:
                        await app.bot.send_message(chat_id=OWNER_ID, text=texto, parse_mode='HTML')
                        c.execute("UPDATE sms_limpios SET reportado = 1 WHERE reportado = 0")
                        conn.commit()
                    except Exception as e: print(f"Error reporte: {e}")
                
                ultimo_reporte = time.time()
            
            conn.close()
        except Exception as e:
            print(f"Error en monitor: {e}")
        
        await asyncio.sleep(900)

# ============ CREADOR DE CUENTAS / COOKIES AMAZON CON CAPTCHA ============
def cerrar_driver(driver):
    try:
        if driver is not None: driver.quit()
    except: pass

def buscar_chromedriver():
    ruta = shutil.which("chromedriver")
    if ruta: return ruta
    for p in ("/usr/bin/chromedriver", "/usr/local/bin/chromedriver", "/usr/lib/chromium/chromedriver"):
        if os.path.exists(p): return p
    return None

def buscar_chromium():
    for nombre in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        ruta = shutil.which(nombre)
        if ruta: return ruta
    for p in ("/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"):
        if os.path.exists(p): return p
    return None

# --- FUNCIÓN SÍNCRONA (SE EJECUTA EN HILO) ---
def proceso_selenium_amazon(update, context, client, numero_amazon, nombre, apellido, password, calle, ciudad, estado, zip_code, texto_datos):
    chat_id = update.effective_chat.id
    loop = context.application.loop
    driver = None

    try:
        import undetected_chromedriver as uc
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC

        options = uc.ChromeOptions()
        options.add_argument('--headless=new')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-gpu')
        options.add_argument('--window-size=1280,800')
        
        chromedriver_path = buscar_chromedriver()
        chromium_path = buscar_chromium()

        if not chromedriver_path:
            asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text=f"{texto_datos}\n❌ <b>No se encontró chromedriver.</b>", parse_mode='HTML'), loop)
            return

        if chromium_path:
            options.binary_location = chromium_path

        driver = uc.Chrome(
            options=options,
            driver_executable_path=chromedriver_path,
            browser_executable_path=chromium_path
        )
        
        # --- IR A LA PÁGINA DE REGISTRO DE ESPAÑA (amazon.es) ---
        driver.get("https://www.amazon.es/ap/register?openid.pape.max_auth_age=0&openid.return_to=https%3A%2F%2Fwww.amazon.es%2F%3F_encoding%3DUTF8%26ref_%3Dnav_newcust&openid.identity=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0%2Fidentifier_select&openid.assoc_handle=esflex&openid.mode=checkid_setup&openid.claimed_id=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0%2Fidentifier_select&openid.ns=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0")
        
        wait = WebDriverWait(driver, 15)
        
        # 1. Verificar si hay Captcha de entrada (Bot check)
        if "Sorry, we just need to make sure" in driver.page_source or "introduce los caracteres" in driver.page_source.lower():
            captcha_path = f"captcha_{chat_id}.png"
            driver.save_screenshot(captcha_path)
            
            with open(captcha_path, 'rb') as f:
                asyncio.run_coroutine_threadsafe(context.bot.send_photo(chat_id=chat_id, photo=InputFile(f), caption="⚠️ <b>Amazon pide un Captcha.</b>\nPor favor, escribe el texto que ves en la imagen en el chat.", parse_mode='HTML'), loop)
            
            os.remove(captcha_path)
            
            captchas_pendientes[chat_id] = {"event": threading.Event(), "solucion": None}
            captchas_pendientes[chat_id]["event"].wait(timeout=120) 
            
            solucion = captchas_pendientes[chat_id]["solucion"]
            del captchas_pendientes[chat_id]
            
            if not solucion:
                cerrar_driver(driver)
                asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text="❌ Tiempo de espera agotado para el Captcha.", parse_mode='HTML'), loop)
                return
                
            try:
                campo_captcha = driver.find_element(By.ID, "captchacharacters")
                campo_captcha.send_keys(solucion)
                driver.find_element(By.XPATH, "//button[@type='submit']").click()
                time.sleep(5)
            except Exception as e:
                cerrar_driver(driver)
                asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text=f"❌ Error al enviar el Captcha: {e}", parse_mode='HTML'), loop)
                return

        asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text="⏳ Llenando formulario...", parse_mode='HTML'), loop)
        
        # 2. Llenar formulario
        wait.until(EC.presence_of_element_located((By.ID, "ap_customer_name"))).send_keys(f"{nombre} {apellido}")
        
        # El campo de teléfono en amazon.es puede venir con el prefijo +34 por defecto.
        # Vamos a intentar escribir el número de USA (+1) directamente.
        try:
            # A veces hay un selector de país antes del número
            try:
                from selenium.webdriver.support.ui import Select
                selector_pais = Select(driver.find_element(By.ID, "auth-country-picker"))
                selector_pais.select_by_value("US")
                time.sleep(1)
            except:
                pass # Si no hay selector, ignorar

            campo_telefono = driver.find_element(By.ID, "ap_phone_number")
            campo_telefono.clear()
            campo_telefono.send_keys(num_amazon_limpio)
        except:
            try:
                link_telefono = driver.find_element(By.ID, "auth-show-password")
                link_telefono.click()
                time.sleep(2)
                campo_telefono = driver.find_element(By.ID, "ap_phone_number")
                campo_telefono.send_keys(num_amazon_limpio)
            except:
                cerrar_driver(driver)
                asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text=f"{texto_datos}\n❌ <b>Amazon no permite registrarse solo con teléfono.</b>", parse_mode='HTML'), loop)
                return

        driver.find_element(By.ID, "ap_password").send_keys(password)
        driver.find_element(By.ID, "ap_password_check").send_keys(password)
        driver.find_element(By.ID, "continue").click()
        
        asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text="⏳ Esperando SMS de Amazon...", parse_mode='HTML'), loop)
        time.sleep(5)
        
        # 3. Esperar OTP
        otp_code = None
        intentos_sms = 0
        while intentos_sms < 12:
            try:
                msgs = client.get_messages(numero_amazon) or []
                for m in msgs:
                    cuerpo = str(m.get("Messagebody", ""))
                    if "amazon" in str(m.get("FromNumber", "")).lower() or "amazon" in cuerpo.lower():
                        match = re.search(r'\b(\d{4,6})\b', cuerpo)
                        if match: 
                            otp_code = match.group(1)
                            break
                if otp_code: break
            except: pass
            time.sleep(10)
            intentos_sms += 1
            
        if not otp_code:
            cerrar_driver(driver)
            asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text=f"{texto_datos}\n❌ <b>No llegó el SMS a tiempo.</b>", parse_mode='HTML'), loop)
            return

        # 4. Ingresar OTP
        asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text=f"⏳ SMS recibido (OTP: {otp_code}). Verificando...", parse_mode='HTML'), loop)
        try:
            campo_otp = wait.until(EC.presence_of_element_located((By.ID, "auth-mfa-otpcode")))
            campo_otp.send_keys(otp_code)
            driver.find_element(By.ID, "auth-signin-button").click()
            time.sleep(5)
            
            # 5. Extraer cookies
            cookies = driver.get_cookies()
            cookie_string = "; ".join([f"{c['name']}={c['value']}" for c in cookies])
            cerrar_driver(driver)
            
            cookie_mostrar = cookie_string[:3800] + "..." if len(cookie_string) > 3800 else cookie_string
            
            # --- MENSAJE FORMATEADO CON NÚMERO, PASS Y COOKIE ---
            mensaje_final = (
                f"✅ <b>¡CUENTA CREADA (España + Dirección USA)!</b>\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"➤ <b>Número:</b> <code>{numero_amazon}</code>\n"
                f"➤ <b>Password:</b> <code>{password}</code>\n"
                f"➤ <b>Dirección:</b> {calle}, {ciudad}, {estado} {zip_code}\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"<b>COOKIE:</b>\n"
                f"<code>{cookie_mostrar}</code>"
            )
            
            asyncio.run_coroutine_threadsafe(context.bot.send_message(
                chat_id=chat_id,
                text=mensaje_final,
                parse_mode='HTML'
            ), loop)
            
        except Exception as e:
            cerrar_driver(driver)
            asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text=f"{texto_datos}\n❌ <b>Error al ingresar OTP:</b> {e}", parse_mode='HTML'), loop)

    except Exception as e:
        cerrar_driver(driver)
        asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text=f"❌ Error crítico: {e}", parse_mode='HTML'), loop)


# --- COMANDO PRINCIPAL (LANZA EL HILO) ---
async def amz_cookie_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")
    if not SMS_DISPONIBLE: return await update.message.reply_text("❌ El servicio de SMS no está disponible.")
    
    msg = await update.message.reply_text("⏳ Iniciando proceso de registro (Captcha Interactivo)...")

    from faker import Faker
    fake = Faker('en_US') # <--- DATOS DE USA (Dirección de pago)
    
    nombre = fake.first_name()
    apellido = fake.last_name()
    password = ''.join(random.choices(string.ascii_letters + string.digits, k=12)) + "!"
    calle = fake.street_address()
    ciudad = fake.city()
    estado = fake.state_abbr()
    zip_code = fake.zipcode()

    texto_datos = ""
    try:
        client = TempNumberClient()
        loop = asyncio.get_running_loop()
        pais_num = "United States"
        
        def fetch_num():
            try:
                nums = client.get_numbers(country_name=pais_num) or []
                for item in nums:
                    num = _extraer_numero(item)
                    if num and not numero_ya_usado(num):
                        return num
                return None
            except: return None
            
        numero_amazon = await loop.run_in_executor(None, fetch_num)
        
        if not numero_amazon:
            return await msg.edit_text("❌ No hay números disponibles en TempNumber para USA. Intenta más tarde.")
            
        guardar_numero_usado(numero_amazon)
        
        # Necesitamos el número limpio para el hilo
        num_amazon_limpio = numero_amazon.replace('+', '').replace(' ', '').replace('-', '')

        texto_datos = (
            f"📦 <b>Datos Generados</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Nombre:</b> {nombre} {apellido}\n"
            f"➤ <b>Pass:</b> <code>{password}</code>\n"
            f"➤ <b>Número:</b> <code>{numero_amazon}</code>\n"
            f"➤ <b>Dirección:</b> {calle}, {ciudad}, {estado} {zip_code}\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        )
        await msg.edit_text(f"{texto_datos}\n⏳ Lanzando navegador en segundo plano...", parse_mode='HTML')

        # LANZAR HILO
        threading.Thread(
            target=proceso_selenium_amazon, 
            args=(update, context, client, numero_amazon, nombre, apellido, password, calle, ciudad, estado, zip_code, texto_datos)
        ).start()

    except Exception as e:
        await msg.edit_text(f"❌ Error al preparar el proceso: {e}")

# --- HANDLER PARA CAPTCHAR LA RESPUESTA DEL CAPTCHA ---
async def recibir_captcha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id in captchas_pendientes:
        captchas_pendientes[chat_id]["solucion"] = update.message.text
        captchas_pendientes[chat_id]["event"].set()
        await update.message.reply_text("✅ Solución recibida. Continuando...")
    else:
        # Si no está esperando, que siga el flujo normal
        await handle_text(update, context)


# ============ EXTRACTOR EXIF ============
async def exif_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")
    if not PIL_DISPONIBLE: return await update.message.reply_text("❌ Pillow no instalado.")

    if not update.message.reply_to_message or not update.message.reply_to_message.photo:
        return await update.message.reply_text("❌ Uso: Responde a una **foto** con `/exif` para extraer metadatos.")
    
    msg = await update.message.reply_text("⏳ Analizando metadatos...")

    try:
        photo_file = await update.message.reply_to_message.photo[-1].get_file()
        file_path = f"exif_{user.id}.jpg"
        await photo_file.download_to_drive(file_path)

        imagen = Image.open(file_path)
        info_exif = imagen._getexif()

        if not info_exif:
            os.remove(file_path)
            return await msg.edit_text("❌ La imagen no contiene metadatos EXIF.")

        datos = {}
        for tag_id, valor in info_exif.items():
            tag = TAGS.get(tag_id, tag_id)
            datos[tag] = valor

        gps_info = ""
        if "GPSInfo" in datos:
            gps_data = {}
            for key in datos["GPSInfo"]: gps_data[GPSTAGS.get(key, key)] = datos["GPSInfo"][key]
            
            def convertir_a_grados(coordenadas):
                def a_grados(val):
                    d, m, s = val
                    return float(d) + (float(m) / 60.0) + (float(s) / 3600.0)
                return a_grados(coordenadas)
            
            try:
                lat = convertir_a_grados(gps_data.get("GPSLatitude", (0,0,0)))
                lat_ref = gps_data.get("GPSLatitudeRef", "N")
                lon = convertir_a_grados(gps_data.get("GPSLongitude", (0,0,0)))
                lon_ref = gps_data.get("GPSLongitudeRef", "E")
                if lat_ref == "S": lat = -lat
                if lon_ref == "W": lon = -lon
                gps_info = f"\n➤ <b>GPS:</b> <a href='https://www.google.com/maps?q={lat},{lon}'>Ver en Google Maps ({lat:.4f}, {lon:.4f})</a>"
            except: gps_info = "\n➤ <b>GPS:</b> Datos corruptos."

        texto = f"📸 <b>{NOMBRE_BOT} | EXIF Data</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        texto += f"➤ <b>Marca:</b> {datos.get('Make', 'N/A')}\n➤ <b>Modelo:</b> {datos.get('Model', 'N/A')}\n"
        texto += f"➤ <b>Software:</b> {datos.get('Software', 'N/A')}\n➤ <b>Fecha:</b> {datos.get('DateTimeOriginal', 'N/A')}\n"
        if gps_info: texto += gps_info + "\n"
        texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"

        await msg.edit_text(texto, parse_mode='HTML', disable_web_page_preview=True)

    except Exception as e: await msg.edit_text(f"❌ Error: {e}")
    finally:
        if os.path.exists(f"exif_{user.id}.jpg"): os.remove(f"exif_{user.id}.jpg")

# ============ GENERADOR DE IDENTIDAD ============
async def identity_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")

    codigo = context.args[0].lower() if context.args else "es"
    locales = {'es': 'es_ES', 'us': 'en_US', 'mx': 'es_MX', 'co': 'es_CO', 'ar': 'es_AR', 'br': 'pt_BR', 'fr': 'fr_FR', 'de': 'de_DE', 'it': 'it_IT', 'uk': 'en_GB', 'ca': 'en_CA', 'au': 'en_AU'}
    locale = locales.get(codigo, 'es_ES')

    msg = await update.message.reply_text("⏳ Generando identidad...")
    try:
        from faker import Faker
        fake = Faker(locale)
        nombre, direccion, telefono, email = fake.name(), fake.address().replace(chr(10), ', '), fake.phone_number(), fake.email()
        nacimiento = fake.date_of_birth(minimum_age=18, maximum_age=45).strftime('%d/%m/%Y')
        
        tarjeta_base = "4" + "".join(str(random.randint(0, 9)) for _ in range(14))
        total = sum((int(d) * 2 - 9 if int(d)*2 > 9 else int(d)*2) if i%2==0 else int(d) for i,d in enumerate(tarjeta_base[::-1]))
        tarjeta_completa = f"{tarjeta_base}{(10 - (total % 10)) % 10}"
        
        texto = (
            f"🕵️ <b>{NOMBRE_BOT} | Identidad Completa</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Nombre:</b> {nombre}\n➤ <b>Nacimiento:</b> {nacimiento}\n"
            f"➤ <b>Dirección:</b> {direccion}\n➤ <b>Teléfono:</b> {telefono}\n"
            f"➤ <b>Email:</b> {email}\n➤ <b>Trabajo:</b> {fake.job()}\n"
            f"➤ <b>Empresa:</b> {fake.company()}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"💳 <b>Tarjeta:</b> <code>{tarjeta_completa}</code>\n"
            f"➤ <b>CVV:</b> {random.randint(100, 999)} | <b>Exp:</b> {random.randint(1,12):02d}/{random.randint(25,30)}\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
        )

        foto_path = f"identity_{user.id}.jpg"
        foto_ok = False
        try:
            response = requests.get("https://thispersondoesnotexist.com/", timeout=10, headers={'User-Agent': 'Mozilla/5.0'})
            if response.status_code == 200 and len(response.content) > 5000: 
                with open(foto_path, 'wb') as f: f.write(response.content)
                foto_ok = True
        except: pass

        if foto_ok and os.path.exists(foto_path):
            try:
                with open(foto_path, 'rb') as f:
                    await update.message.reply_photo(photo=InputFile(f, filename="identity.jpg"), caption=texto, parse_mode='HTML')
                os.remove(foto_path); await msg.delete()
            except:
                if os.path.exists(foto_path): os.remove(foto_path)
                await msg.edit_text(texto + "\n\n<i>(No se pudo cargar la foto)</i>", parse_mode='HTML')
        else: await msg.edit_text(texto + "\n\n<i>(No se pudo cargar la foto)</i>", parse_mode='HTML')

    except Exception as e:
        await msg.edit_text(f"❌ Error: {e}")
        if os.path.exists(f"identity_{user.id}.jpg"): os.remove(f"identity_{user.id}.jpg")

# ============ BÚSQUEDA DE USUARIOS ============
async def user_search_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")
    if not context.args: return await update.message.reply_text("❌ Uso: `.user <nombre_de_usuario>`")

    username = context.args[0].strip()
    msg = await update.message.reply_text(f"🔍 Buscando `{username}`...")

    try:
        url = f"https://whatsmyname.app/?q={username}"
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36'}
        response = requests.get(url, headers=headers, timeout=20)
        if response.status_code != 200: raise Exception("Bloqueo")

        import re
        html = response.text; encontrados = []
        patron = re.findall(r'<td[^>]*>([^<]+)</td>.*?<a[^>]*href="([^"]+)"[^>]*>', html, re.DOTALL)
        
        for sitio, link in patron:
            sitio_limpio = sitio.strip()
            if sitio_limpio and link and username.lower() in link.lower():
                if 'whatsmyname' not in link.lower() and 'github.com' not in link.lower():
                    encontrados.append((sitio_limpio, link))

        encontrados = list(set(encontrados))[:15]
        if not encontrados:
            return await msg.edit_text(f"🔍 <b>Búsqueda</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>Usuario:</b> <code>{username}</code>\n➤ <b>Resultado:</b> ❌ No se encontraron perfiles.\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>", parse_mode='HTML')

        texto = f"🔍 <b>{NOMBRE_BOT} | User Recon</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>Usuario:</b> <code>{username}</code>\n➤ <b>Encontrado en {len(encontrados)} sitios:</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        for sitio, link in encontrados: texto += f"✅ <b>{sitio[:20]}:</b> <a href='{link}'>Ver perfil</a>\n"
        texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"

        await msg.edit_text(texto, parse_mode='HTML', disable_web_page_preview=True)
    except Exception as e:
        kb = [[InlineKeyboardButton("🔍 Buscar en WhatsMyName ↗", url=f"https://whatsmyname.app/?q={username}")]]
        await msg.edit_text(f"⚠️ <b>Búsqueda Bloqueada</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\nEl servidor está bloqueando la conexión automática.\n➤ Haz clic abajo para buscar manualmente.", reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')

# ============ COMANDOS OSINT ============
async def myip_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    texto = f"🌐 <b>{NOMBRE_BOT} | Tu IP</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <a href='https://ifconfig.me/ip'>Ver mi IP</a>\n\n<i>Úsalo con:</i> <code>.risk TU_IP</code>"
    await update.message.reply_text(texto, parse_mode='HTML', disable_web_page_preview=True)

async def risk_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not context.args: return await update.message.reply_text("❌ Uso: `.risk <IP>`")
    if not SCAM_USER or not SCAM_KEY: return await update.message.reply_text("❌ Faltan credenciales.")
    ip = context.args[0]; msg = await update.message.reply_text("⏳ Consultando...")
    try:
        data = requests.get(f"https://{SCAM_HOST}/v3/{SCAM_USER}/?key={SCAM_KEY}&ip={ip}", timeout=10).json()
        if data.get("scamalytics", {}).get("status") == "ok":
            scam = data["scamalytics"]; proxy = scam.get("scamalytics_proxy", {})
            texto = f"🕵️ <b>{NOMBRE_BOT} | IP Risk</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>IP:</b> <code>{scam.get('ip', ip)}</code>\n➤ <b>Score:</b> {scam.get('scamalytics_score', 0)}/100\n➤ <b>Riesgo:</b> {scam.get('scamalytics_risk', 'N/A').upper()}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>VPN:</b> {'✅' if proxy.get('is_vpn') else '❌'}\n➤ <b>Datacenter:</b> {'✅' if proxy.get('is_datacenter') else '❌'}\n➤ <b>Proxy:</b> {'✅' if proxy.get('is_resproxy') else '❌'}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
            await msg.edit_text(texto, parse_mode='HTML', disable_web_page_preview=True)
        else: await msg.edit_text("❌ Error API.")
    except Exception as e: await msg.edit_text(f"❌ Error: {e}")

# ============ DIRECCIONES ============
async def dir_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")
    
    if not context.args:
        menu = f"⚡ <b>{NOMBRE_BOT} | Address Generator</b>\n➖➖➖➖➖➖➖➖➖➖\n➡️ Use: <code>/dir [country_code]</code>\n➖➖➖➖➖➖➖➖➖➖\n🇪🇸 ES │ 🇹🇷 TR │ 🇺🇸 US │ 🇳🇱 NL\n🇲🇽 MX │ 🇧🇪 BE │ 🇨🇴 CO │ 🇸🇪 SE\n🇦🇷 AR │ 🇳🇴 NO │ 🇧🇷 BR │ 🇫🇮 FI\n🇫🇷 FR │ 🇩🇰 DK │ 🇩🇪 DE │ 🇵🇱 PL\n🇮🇹 IT │ 🇬🇷 GR │ 🇬🇧 UK │ 🇵🇹 PT\n🇨🇦 CA │ 🇨🇭 CH │ 🇨🇱 CL │ 🇦🇹 AT"
        return await update.message.reply_text(menu, parse_mode='HTML')
    await ejecutar_generacion_dir(update, context, user, context.args[0].lower(), await update.message.reply_text("⏳ Generando..."))

async def ejecutar_generacion_dir(update: Update, context: ContextTypes.DEFAULT_TYPE, user, codigo, msg):
    locales = {'es': 'es_ES', 'tr': 'tr_TR', 'us': 'en_US', 'nl': 'nl_NL', 'mx': 'es_MX', 'be': 'nl_BE', 'co': 'es_CO', 'se': 'sv_SE', 'ar': 'es_AR', 'no': 'no_NO', 'br': 'pt_BR', 'fi': 'fi_FI', 'fr': 'fr_FR', 'dk': 'dk_DK', 'de': 'de_DE', 'pl': 'pl_PL', 'it': 'it_IT', 'gr': 'el_GR', 'uk': 'en_GB', 'pt': 'pt_PT', 'ca': 'en_CA', 'ch': 'de_CH', 'cl': 'es_CL', 'at': 'de_AT'}
    if codigo not in locales: return await msg.edit_text("❌ Código no soportado.")
    try:
        from faker import Faker
        try: fake = Faker(locales[codigo]); nombre_pais = fake.current_country()
        except: fake = Faker('es_ES'); nombre_pais = codigo.upper()
        direccion = fake.address().replace('\n', ', ')
        texto = f"<a href='tg://user?id={user.id}'>{user.first_name}</a>\n<code>.dir {codigo}</code>\n⚡ <b>{NOMBRE_BOT} | Address</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>Country:</b> {nombre_pais}\n➤ <b>Full:</b> {direccion}\n➤ <b>City:</b> <code>{fake.city()}</code>\n➤ <b>Phone:</b> <code>{fake.phone_number()}</code>\n➤ <b>ZIP:</b> <code>{fake.postcode()}</code>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
        kb = [[InlineKeyboardButton("🔄 Re-Gen", callback_data='btn_regen_dir', api_kwargs={"style": "primary"})]]
        ultima_dir[user.id] = codigo
        if msg: await msg.edit_text(texto, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')
        else: await update.callback_query.message.edit_text(texto, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')
    except Exception as e:
        if msg: await msg.edit_text(f"❌ Error: {e}")

# ============ GEN CC ============
async def gen_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")
    if not context.args: return await update.message.reply_text("❌ Uso: `.gen BIN|MES|AÑO|CVV`")
    
    arg = " ".join(context.args).replace('/', '|'); partes = arg.split('|')
    cantidad = 10
    if len(partes) >= 5 and partes[-1].isdigit(): cantidad = min(int(partes[-1]), 50); partes = partes[:-1]
    ultimo_gen[user.id] = {"arg": "|".join(partes), "cantidad": cantidad}
    
    bin_num = limpiar_numero(partes[0])[:6]; info_bin = consultar_bin(bin_num)
    tarjetas = generar_tarjetas(cantidad, partes[0], partes[1] if len(partes)>1 else None, partes[2] if len(partes)>2 else None, partes[3] if len(partes)>3 else None)
    
    texto = f"<a href='tg://user?id={user.id}'>{user.first_name}</a>\n<code>.gen {'|'.join(partes)}</code>\n⚡ <b>{NOMBRE_BOT} | CC Gen</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
    for t in tarjetas: texto += f"<code>{t}</code>\n"
    texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>Bin:</b> {bin_num}\n➤ <b>Info:</b> {info_bin.get('scheme', 'N/A').upper() if info_bin else 'N/A'}\n➤ <b>Issuer:</b> {info_bin.get('bank', 'N/A').upper() if info_bin else 'N/A'}\n➤ <b>Country:</b> {info_bin.get('country', 'N/A').upper() if info_bin else 'N/A'}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
    kb = [[InlineKeyboardButton("⚙️ Re-Gen", callback_data='btn_regen', api_kwargs={"style": "primary"})]]
    await update.message.reply_text(texto, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')

# ============ COMANDOS BÁSICOS ============
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    registrar_usuario(user.id, user.first_name, f"@{user.username}" if user.username else "N/A")
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    rango = "⭐ VIP" if es_vip(user.id) else "👤 Normal"
    if es_owner(user.id): rango = "👑 Fundador"
    elif es_admin(user.id): rango = "🛡️ Admin"
    
    caption = f"🌸 <b>{NOMBRE_BOT.upper()}</b> 🌸\n║  ✨ Nuevo Proyecto ✨            ║\n╚══════════════════════════════════════╝\n\n👤 <b>Usuario:</b> {user.first_name}\n🆔 <b>ID:</b> <code>{user.id}</code>\n🏆 <b>Rango:</b> {rango}\n\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n👉 Usa /cmds para abrir el panel interactivo."
    keyboard = [[InlineKeyboardButton("📰 References ↗", url="https://t.me/tu_canal", api_kwargs={"style": "danger"}), InlineKeyboardButton("📈 Updates ↗", url="https://t.me/tu_canal", api_kwargs={"style": "success"})]]
    try: await update.message.reply_photo(photo=START_IMAGE, caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
    except: await update.message.reply_text(caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')

async def cmds_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    caption = f"🦾 <b>{NOMBRE_BOT} | Command Panel</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n⚪ Gateways: 4 | Tools: 23\n⚪ Api Status: Online ✅\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔥 Bot Version: 1.3 ⚡️"
    keyboard = [
        [InlineKeyboardButton("⚡ Gateways", callback_data='menu_gateways', api_kwargs={"style": "primary"}), InlineKeyboardButton("⚙️ Tools", callback_data='menu_tools', api_kwargs={"style": "primary"})], 
        [InlineKeyboardButton("📰 References ↗", url="https://t.me/tu_canal", api_kwargs={"style": "danger"}), InlineKeyboardButton("🆓 Free Group ↗", url="https://t.me/tu_grupo", api_kwargs={"style": "success"})], 
        [InlineKeyboardButton("📈 Updates ↗", url="https://t.me/tu_canal", api_kwargs={"style": "danger"}), InlineKeyboardButton("💸 Buy Sukuna ↗", url="https://t.me/tu_contacto", api_kwargs={"style": "success"})]
    ]
    if es_admin(user.id): keyboard.append([InlineKeyboardButton("👑 Panel de Control", callback_data='owner_panel', api_kwargs={"style": "danger"})])
    try: await update.message.reply_photo(photo=START_IMAGE, caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
    except: await update.message.reply_text(caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')

async def me_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    datos = obtener_usuario(user.id) or (user.id, user.first_name, "N/A", 0, 0, 0, "N/A", 0, "N/A")
    uid, nombre, username, es_vip_val, baneado, crds, expiracion, creditos, ultimo_diario = datos
    rol = "FUNDADOR" if es_owner(uid) else "ADMIN" if es_admin(uid) else "USER"
    texto = f"🦾 <b>{NOMBRE_BOT} | User Info</b> ⛈\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>User:</b> {nombre} (<code>{uid}</code>)\n🔘 <b>Username:</b> {username}\n🔘 <b>Plan:</b> PREMIUM | Role: {rol}\n🔘 <b>Status:</b> {'BANNED 🚫' if baneado else 'ACTIVE 🟢'}\n🔘 <b>Créditos:</b> {creditos}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n🔥 <b>Bot Version:</b> 1.3 ⛈"
    await update.message.reply_text(texto, parse_mode='HTML')

async def daily_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    datos = obtener_usuario(user.id)
    if not datos: return await update.message.reply_text("❌ Usa /start primero.")
    if datos[8] == datetime.now().strftime("%Y-%m-%d"): return await update.message.reply_text("⏳ Ya reclamaste hoy.")
    agregar_creditos(user.id, 10)
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("UPDATE usuarios SET ultimo_diario = ? WHERE id = ?", (datetime.now().strftime("%Y-%m-%d"), user.id))
        conn.commit(); conn.close()
    except: pass
    await update.message.reply_text("✅ Has reclamado **10 créditos**.")

async def buyvip_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    datos = obtener_usuario(user.id)
    if not datos or datos[7] < 100: return await update.message.reply_text(f"❌ Necesitas 100 créditos.")
    quitar_creditos(user.id, 100); cambiar_vip(user.id, 1)
    await update.message.reply_text("👑 ¡Felicidades! Has comprado VIP por 1 día.")

async def stealth_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not es_admin(user.id): return await update.message.reply_text("❌ Solo admins.")
    context.user_data['stealth'] = not context.user_data.get('stealth', False)
    await update.message.reply_text("🕵️ Modo Incógnito " + ("ACTIVADO" if context.user_data['stealth'] else "DESACTIVADO"))

async def setname_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global NOMBRE_BOT
    if not es_admin(update.effective_user.id): return
    if not context.args: return await update.message.reply_text(f"ℹ️ Nombre actual: {NOMBRE_BOT}")
    NOMBRE_BOT = " ".join(context.args); guardar_nombre(NOMBRE_BOT)
    await update.message.reply_text(f"✅ Nombre cambiado a: {NOMBRE_BOT}")

# ============ BANEO Y OSINT ============
async def ban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not es_admin(user.id): return await update.message.reply_text("❌ Solo admins.")
    if not context.args: return await update.message.reply_text("❌ Uso: `/ban <ID>`")
    try:
        if banear_usuario(int(context.args[0]), 1): await update.message.reply_text("✅ Baneado.")
        else: await update.message.reply_text("❌ Error.")
    except: await update.message.reply_text("❌ ID inválido.")

async def unban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not es_admin(user.id): return await update.message.reply_text("❌ Solo admins.")
    if not context.args: return await update.message.reply_text("❌ Uso: `/unban <ID>`")
    try:
        if banear_usuario(int(context.args[0]), 0): await update.message.reply_text("✅ Desbaneado.")
        else: await update.message.reply_text("❌ Error.")
    except: await update.message.reply_text("❌ ID inválido.")

async def ip_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not context.args: return await update.message.reply_text("❌ Uso: `.ip <IP>`")
    msg = await update.message.reply_text("⏳ Consultando...")
    try:
        res = requests.get(f"http://ip-api.com/json/{context.args[0]}?fields=status,message,country,regionName,city,isp,org,query,timezone,lat,lon", timeout=5).json()
        if res['status'] == 'success':
            texto = f"🌐 <b>{NOMBRE_BOT} | IP Lookup</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>IP:</b> <code>{res['query']}</code>\n➤ <b>País:</b> {res['country']}\n➤ <b>Región:</b> {res['regionName']}\n➤ <b>Ciudad:</b> {res['city']}\n➤ <b>ISP:</b> {res['isp']}\n➤ <b>Org:</b> {res['org']}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
            await msg.edit_text(texto, parse_mode='HTML')
        else: await msg.edit_text(f"❌ Error: {res.get('message', 'IP inválida')}")
    except Exception as e: await msg.edit_text(f"❌ Error: {e}")

async def fake_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not context.args: return await update.message.reply_text("❌ Uso: `.fake <país>`")
    codigo = context.args[0].lower()
    locales = {'es': 'es_ES', 'us': 'en_US', 'mx': 'es_MX', 'co': 'es_CO', 'ar': 'es_AR', 'br': 'pt_BR', 'fr': 'fr_FR', 'de': 'de_DE', 'it': 'it_IT', 'uk': 'en_GB'}
    try:
        from faker import Faker
        fake = Faker(locales.get(codigo, 'es_ES'))
        tarjeta_base = "4" + "".join(str(random.randint(0, 9)) for _ in range(14))
        total = sum((int(d) * 2 - 9 if int(d)*2 > 9 else int(d)*2) if i%2==0 else int(d) for i,d in enumerate(tarjeta_base[::-1]))
        tarjeta = f"{tarjeta_base}{(10 - (total % 10)) % 10}"
        
        texto = f"🕵️ <b>{NOMBRE_BOT} | Fake</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>Nombre:</b> {fake.name()}\n➤ <b>Dirección:</b> {fake.address().replace(chr(10), ', ')}\n➤ <b>Teléfono:</b> {fake.phone_number()}\n➤ <b>Email:</b> {fake.email()}\n➤ <b>Tarjeta:</b> <code>{tarjeta}</code>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
        await update.message.reply_text(texto, parse_mode='HTML')
    except Exception as e: await update.message.reply_text(f"❌ Error: {e}")

async def info_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not context.args: return await update.message.reply_text("❌ Uso: `.info +1234567890`")
    try:
        parsed = phonenumbers.parse(context.args[0], None)
        if phonenumbers.is_valid_number(parsed):
            texto = f"📱 <b>{NOMBRE_BOT} | Phone Info</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>Número:</b> <code>{context.args[0]}</code>\n➤ <b>País:</b> {geocoder.description_for_number(parsed, 'es')}\n➤ <b>Operador:</b> {carrier.name_for_number(parsed, 'es') or 'Desc'}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
            await update.message.reply_text(texto, parse_mode='HTML')
        else: await update.message.reply_text("❌ Número inválido.")
    except Exception as e: await update.message.reply_text(f"❌ Error: {e}")

# ============ DESCARGAS ============
async def descargar_worker():
    while True:
        update, context, url, user = await cola_descargas.get()
        try: await ejecutar_descarga(update, context, url, user)
        except Exception as e: print(f"Error worker: {e}")
        finally: cola_descargas.task_done()

async def down_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not context.args: return await update.message.reply_text("❌ Uso: `.down <enlace>`")
    if not shutil.which("yt-dlp") or not shutil.which("ffmpeg"): return await update.message.reply_text("❌ Faltan herramientas.")
    if cola_descargas.qsize() >= 3: return await update.message.reply_text("⏳ Servidor ocupado.")
    await update.message.reply_text("📥 Enlace en cola...")
    await cola_descargas.put((update, context, context.args[0], user))

async def ejecutar_descarga(update, context, url, user):
    msg = await update.message.reply_text("⏳ Procesando...")
    timestamp = int(time.time()); archivo_salida = None
    try:
        archivo_salida = f"video_{user.id}_{timestamp}.mp4"
        titulo = "Video"
        try:
            meta = subprocess.run(["yt-dlp", "--dump-json", "--no-download", url], capture_output=True, text=True, timeout=30)
            if meta.returncode == 0: titulo = json.loads(meta.stdout).get('title', 'Video')
        except: pass

        subprocess.run(["yt-dlp", "--format", "b", "--no-warnings", "-o", archivo_salida, url], check=True, capture_output=True, timeout=120)

        if os.path.exists(archivo_salida):
            archivos_audio[f"{user.id}_{timestamp}"] = archivo_salida
            caption = f"🎬 <b>{titulo}</b>\n\n〰️ Req By: {user.first_name}"
            kb = [[InlineKeyboardButton("🎵 Extraer Audio", callback_data=f"audio_{user.id}_{timestamp}")]]
            await update.message.reply_video(video=open(archivo_salida, 'rb'), caption=caption, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')
            await msg.delete()
            await asyncio.sleep(300) 
            if os.path.exists(archivo_salida):
                os.remove(archivo_salida); archivos_audio.pop(f"{user.id}_{timestamp}", None)
        else: await msg.edit_text("❌ No se pudo descargar.")
    except subprocess.TimeoutExpired: await msg.edit_text("❌ Archivo grande.")
    except Exception as e:
        await msg.edit_text(f"❌ Error: {e}")
        if archivo_salida and os.path.exists(archivo_salida): os.remove(archivo_salida)

# ============ COMANDOS MISCELÁNEOS ============
async def bin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not context.args: return await update.message.reply_text("❌ Uso: `.bin 411841...`")
    bin_num = limpiar_numero(context.args[0])[:6]; info = consultar_bin(bin_num)
    texto = f"<a href='tg://user?id={user.id}'>{user.first_name}</a>\n<code>.bin {bin_num}</code>\n⚡ <b>{NOMBRE_BOT} | BIN Lookup</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>BIN:</b> {bin_num}\n➤ <b>Info:</b> {info.get('scheme', 'N/A').upper() if info else 'N/A'} - {info.get('type', 'N/A').upper() if info else 'N/A'}\n➤ <b>Issuer:</b> {info.get('bank', 'N/A').upper() if info else 'N/A'}\n➤ <b>Country:</b> {info.get('country', 'N/A').upper() if info else 'N/A'} {info.get('emoji', '🏳️') if info else '🏳️'}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
    await update.message.reply_text(texto, parse_mode='HTML')

async def check_gratis_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not context.args or len(context.args[0].split('|')) != 4: return await update.message.reply_text("❌ Uso: `.check_gratis NUM|MES|AÑO|CVV`")
    p = context.args[0].split('|')
    texto = f"🦾 <b>{NOMBRE_BOT} | Validación</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>Número:</b> <code>{p[0]}</code>\n➤ <b>Resultado:</b> {'✅ VÁLIDA' if luhn_check(limpiar_numero(p[0])) else '❌ INVÁLIDA'}\n➤ <b>Tipo:</b> {detectar_tipo(limpiar_numero(p[0]))}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>"
    await update.message.reply_text(texto, parse_mode='HTML')

async def mss1_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Límite alcanzado.")
    tarjetas = []
    if update.message.reply_to_message: tarjetas.extend(re.findall(r'(\d{15,16}\|\d{1,2}\|\d{2,4}\|\d{3,4})', update.message.reply_to_message.text or ""))
    if context.args: tarjetas.extend(re.findall(r'(\d{15,16}\|\d{1,2}\|\d{2,4}\|\d{3,4})', " ".join(context.args)))
    if not tarjetas: return await update.message.reply_text("❌ Responde a un mensaje o escribe tarjetas.")
    tarjetas = list(set(tarjetas))[:50]
    msg = await update.message.reply_text(f"⏳ Verificando {len(tarjetas)}...")
    lives = [t for t in tarjetas if luhn_check(t.split('|')[0])]
    for l in lives: guardar_live(l, user.id)
    texto = f"🦾 <b>{NOMBRE_BOT} | Masivo</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n✅ <b>LIVES ({len(lives)}):</b>\n"
    for l in lives: texto += f"`{l}`\n"
    texto += f"\n❌ <b>DEAD:</b> {len(tarjetas)-len(lives)}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>"
    await msg.edit_text(texto, parse_mode='HTML')

async def mislives_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    lives = obtener_lives(user.id)
    if not lives: return await update.message.reply_text("❌ No hay LIVES guardadas.")
    archivo = f"lives_{user.id}.txt"
    try:
        with open(archivo, "w") as f:
            for l in lives: f.write(f"{l[0]}\n")
        await update.message.reply_document(document=open(archivo, 'rb'), caption=f"✅ Tus {len(lives)} LIVES.")
    except Exception as e: await update.message.reply_text(f"❌ Error: {e}")
    finally:
        if os.path.exists(archivo): os.remove(archivo)

# ============ ADMIN ============
async def owner_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if not es_admin(update.effective_user.id): return await query.answer("❌ No permisos.", show_alert=True)
    total, vips = 0, 0
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM usuarios"); total = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM usuarios WHERE es_vip=1"); vips = c.fetchone()[0]
        conn.close()
    except: pass
    
    caption = f"👑 <b>{NOMBRE_BOT} | Fundador Panel</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n👥 Usuarios: <b>{total}</b>\n⭐ VIPs: <b>{vips}</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>"
    keyboard = [[InlineKeyboardButton("👥 Gestionar Usuarios", callback_data='admin_users_0', api_kwargs={"style": "primary"})], [InlineKeyboardButton("📢 Broadcast", callback_data='admin_broadcast', api_kwargs={"style": "success"})], [InlineKeyboardButton("🚫 Cerrar", callback_data='btn_back_main', api_kwargs={"style": "danger"})]]
    try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
    except: await query.message.reply_text(caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')

async def admin_list_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if not es_admin(update.effective_user.id): return
    page = int(query.data.split('_')[-1]); limit = 5; offset = page * limit
    usuarios, total = [], 0
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT id, nombre, es_vip FROM usuarios LIMIT ? OFFSET ?", (limit, offset)); usuarios = c.fetchall()
        c.execute("SELECT COUNT(*) FROM usuarios"); total = c.fetchone()[0]
        conn.close()
    except: pass
    
    caption = f"👥 <b>Usuarios</b> (Pág {page+1})\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"; keyboard = []
    for u_id, nombre, vip in usuarios:
        caption += f"🆔 <code>{u_id}</code> | {nombre} | {'⭐' if vip else '👤'}\n"
        keyboard.append([InlineKeyboardButton(f"{'❌ Quitar' if vip else '⭐ Dar'} VIP", callback_data=f"admin_{'unvip' if vip else 'setvip'}_{u_id}", api_kwargs={"style": "danger" if vip else "success"})])
    
    nav = []
    if page > 0: nav.append(InlineKeyboardButton("⬅️", callback_data=f'admin_users_{page-1}', api_kwargs={"style": "primary"}))
    if offset + limit < total: nav.append(InlineKeyboardButton("➡️", callback_data=f'admin_users_{page+1}', api_kwargs={"style": "primary"}))
    if nav: keyboard.append(nav)
    keyboard.append([InlineKeyboardButton("🔙 Volver", callback_data='owner_panel', api_kwargs={"style": "danger"})])
    try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
    except: pass

async def admin_toggle_vip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer("✅ Hecho")
    if not es_admin(update.effective_user.id): return
    data = query.data.split('_'); cambiar_vip(int(data[2]), 1 if data[1] == 'setvip' else 0)
    await admin_list_users(update, context)

async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_admin(update.effective_user.id) or not context.args: return await update.message.reply_text("❌ Uso: `/broadcast <msg>`")
    msg = ' '.join(context.args); msg_espera = await update.message.reply_text("⏳ Enviando...")
    us = []
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT id FROM usuarios"); us = c.fetchall(); conn.close()
    except: pass
    exitos, fallos = 0, 0
    for (uid,) in us:
        try: 
            await context.bot.send_message(uid, f"📢 <b>ADMIN:</b>\n\n{msg}", parse_mode='HTML'); exitos += 1; await asyncio.sleep(0.1) 
        except: fallos += 1
    await msg_espera.edit_text(f"✅ **Broadcast finalizado.**\n📬 Enviados: {exitos}\n❌ Fallidos: {fallos}")

# ============ BOTONES ============
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user = query.from_user 
    
    if query.data.startswith('reactivar_'):
        partes = query.data.split('_')
        if len(partes) >= 4:
            numero = partes[1]
            plataforma = partes[2]
            pais = partes[3].replace('_', ' ') 
            
            sesion = sesiones_sms.get(user.id)
            if sesion and sesion.get("task") and not sesion["task"].done():
                return await query.answer("⏳ Ya está activo.", show_alert=True)
                
            await query.answer("🔄 Reactivando escucha por 3 min...", show_alert=True)
            
            tiempo_inicio = time.time()
            texto = (
                f"📱 <b>{NOMBRE_BOT} | Escucha Reactivada</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"➤ <b>Plataforma:</b> {plataforma}\n➤ <b>País:</b> {pais}\n"
                f"➤ <b>Número:</b> <code>{numero}</code>\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"➤ <b>El bot está escuchando de nuevo (3 min)...</b>\n"
            )
            kb = [[InlineKeyboardButton("🔄 Reactivar de Nuevo", callback_data=f"reactivar_{numero}_{plataforma}_{partes[3]}")]]
            try:
                await query.edit_message_text(texto, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')
            except:
                await query.message.reply_text(texto, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')

            task = asyncio.create_task(escuchar_sms(update, context, numero, plataforma, pais, tiempo_inicio, user.id))
            sesiones_sms[user.id] = {"pais": pais, "numero": numero, "task": task, "chat_id": update.effective_chat.id}
            task.add_done_callback(lambda _t, uid=user.id: sesiones_sms.pop(uid, None))
            return

    if query.data.startswith('sms_plat_'): await sms_platform_selected(update, context)
    elif query.data.startswith('sms_pais_'): await sms_country_selected(update, context)
    elif query.data == 'sms_back':
        sesion_previa = sesiones_sms.pop(user.id, None)
        if sesion_previa and sesion_previa.get("task"): sesion_previa["task"].cancel()
        keyboard, row = [], []
        for nombre in PLATAFORMAS:
            row.append(InlineKeyboardButton(nombre, callback_data=f"sms_plat_{nombre}"))
            if len(row) == 2: keyboard.append(row); row = []
        if row: keyboard.append(row)
        keyboard.append([InlineKeyboardButton("❌ Cerrar", callback_data="sms_close")])
        try: await query.message.edit_text(f"📱 <b>{NOMBRE_BOT} | SMS Virtual</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ Selecciona la plataforma:", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass
    elif query.data == 'sms_close':
        sesion = sesiones_sms.pop(user.id, None)
        if sesion and sesion.get("task"): sesion["task"].cancel()
        try: await query.message.delete()
        except: pass
    
    elif query.data == 'btn_regen_dir':
        codigo = ultima_dir.get(user.id)
        if not codigo: return await query.message.reply_text("❌ Usa .dir primero.")
        await ejecutar_generacion_dir(update, context, user, codigo, None)
    elif query.data == 'btn_regen':
        datos = ultimo_gen.get(user.id)
        if not datos: return await query.message.reply_text("❌ Usa .gen primero.")
        partes = datos["arg"].split('|')
        tarjetas = generar_tarjetas(datos["cantidad"], partes[0], partes[1] if len(partes)>1 else None, partes[2] if len(partes)>2 else None, partes[3] if len(partes)>3 else None)
        info_bin = consultar_bin(limpiar_numero(partes[0])[:6])
        texto = f"<a href='tg://user?id={user.id}'>{user.first_name}</a>\n<code>.gen {datos['arg']}</code>\n⚡ <b>{NOMBRE_BOT} | CC Generator</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        for t in tarjetas: texto += f"<code>{t}</code>\n"
        texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>Bin:</b> {limpiar_numero(partes[0])[:6]}\n➤ <b>Info:</b> {info_bin.get('scheme', 'N/A').upper() if info_bin else 'N/A'}\n➤ <b>Issuer:</b> {info_bin.get('bank', 'N/A').upper() if info_bin else 'N/A'}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
        try: await query.message.edit_text(texto, reply_markup=query.message.reply_markup, parse_mode='HTML')
        except: await query.message.reply_text(texto, parse_mode='HTML')
            
    elif query.data.startswith('audio_'):
        key = query.data.replace('audio_', '')
        if key in archivos_audio and os.path.exists(archivos_audio[key]):
            await query.answer("⏳ Extrayendo...")
            archivo_audio = f"audio_{key}.mp3"
            try:
                subprocess.run(["ffmpeg", "-i", archivos_audio[key], "-q:a", "0", "-map", "a", archivo_audio, "-y"], check=True, capture_output=True, timeout=60)
                await query.message.reply_audio(audio=open(archivo_audio, 'rb'), caption="🎵 Audio extraído")
                os.remove(archivo_audio)
            except Exception as e: await query.message.reply_text(f"❌ Error: {e}")
        else: await query.answer("❌ Video expiró.", show_alert=True)

    elif query.data == 'owner_panel': await owner_panel(update, context)
    elif query.data == 'admin_broadcast':
        texto_instruccion = "📢 <b>MENSAJE GLOBAL</b>\n\nUsa:\n\n<code>/broadcast Tu mensaje</code>\n\n⚠️ <i>Se enviará a todos.</i>"
        keyboard = [[InlineKeyboardButton("🔙 Volver", callback_data='owner_panel', api_kwargs={"style": "danger"})]]
        try: await query.message.edit_caption(caption=texto_instruccion, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass
    elif query.data.startswith('admin_users_'): await admin_list_users(update, context)
    elif query.data.startswith('admin_setvip_') or query.data.startswith('admin_unvip_'): await admin_toggle_vip(update, context)
    
    elif query.data == 'menu_gateways':
        caption = f"🦾 <b>{NOMBRE_BOT} | Gateways</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 Active: 4 🟩\n🔘 Inactive: 0 ❌\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>"
        keyboard = [[InlineKeyboardButton("🔘 Auth", callback_data='gw_auth', api_kwargs={"style": "primary"}), InlineKeyboardButton("🔘 Charge", callback_data='gw_charge', api_kwargs={"style": "primary"})], [InlineKeyboardButton("🆓 Free Gate", callback_data='gw_free', api_kwargs={"style": "success"})], [InlineKeyboardButton("🚫 Back", callback_data='btn_back_main', api_kwargs={"style": "danger"})]]
        try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass
    elif query.data == 'gw_auth':
        caption = f"🦾 <b>{NOMBRE_BOT} | Auth</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>Braintree</b> | ON ✅\n   ➤ <code>.check_braintree ...</code>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>Stripe</b> | ON ✅\n   ➤ <code>.check_stripe ...</code>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>Free Gate</b> | ON ✅\n   ➤ <code>.check_gratis ...</code>"
        keyboard = [[InlineKeyboardButton("🚫 Back", callback_data='menu_gateways', api_kwargs={"style": "danger"})]]
        try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass
    elif query.data == 'gw_charge':
        caption = f"🦾 <b>{NOMBRE_BOT} | Charge</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>Stripe $1</b> | ON ✅\n   ➤ <code>.check_stripe ...</code>"
        keyboard = [[InlineKeyboardButton("🚫 Back", callback_data='menu_gateways', api_kwargs={"style": "danger"})]]
        try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass
    elif query.data == 'gw_free':
        caption = f"🦾 <b>{NOMBRE_BOT} | Free Gate</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>Luhn</b> | ON ✅\n   ➤ <code>.check_gratis ...</code>"
        keyboard = [[InlineKeyboardButton("🚫 Back", callback_data='menu_gateways', api_kwargs={"style": "danger"})]]
        try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass

    elif query.data == 'menu_tools':
        tools_text = (
            f"⚙️ <b>{NOMBRE_BOT} | Tools (Pág 1)</b>\n"
            "<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            "1️⃣ `/gen` - Generar Tarjetas\n"
            "2️⃣ `/bin` - Consultar BIN\n"
            "3️⃣ `/me` - Ver tu Perfil\n"
            "4️⃣ `/check_gratis` - Validación Luhn\n"
            "5️⃣ `/mass1` - Verificador Masivo\n"
            "6️⃣ `/mislives` - Descargar LIVES\n"
            "7️⃣ `/daily` - Reclamar créditos\n"
            "8️⃣ `/buyvip` - Comprar VIP\n"
            "9️⃣ `/stealth` - Modo Incógnito\n"
            "🔟 `/dir` - Generar Dirección\n"
            "1️⃣1️⃣ `/down` - Descargar Video/Fotos\n"
            "1️⃣2️⃣ `/ip` - Info de IP\n"
            "<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            "💡 <i>Página 1 de 2</i>"
        )
        kb_tools = [[InlineKeyboardButton("Siguiente Pág ➡️", callback_data='menu_tools_2', api_kwargs={"style": "primary"})], [InlineKeyboardButton("🚫 Back", callback_data='btn_back_main', api_kwargs={"style": "danger"})]]
        try: await query.message.edit_caption(caption=tools_text, reply_markup=InlineKeyboardMarkup(kb_tools), parse_mode='HTML')
        except: pass

    elif query.data == 'menu_tools_2':
        tools_text = (
            f"⚙️ <b>{NOMBRE_BOT} | Tools (Pág 2)</b>\n"
            "<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            "1️⃣3️⃣ `/fake` - Identidad Falsa\n"
            "1️⃣4️⃣ `/info` - Info de Teléfono\n"
            "1️⃣5️⃣ `/myip` - Ver tu IP\n"
            "1️⃣6️⃣ `/risk` - Riesgo de IP\n"
            "1️⃣7️⃣ `/sms` - Número Virtual SMS\n"
            "1️⃣8️⃣ `/identity` - Identidad Completa\n"
            "1️⃣9️⃣ `/user` - Buscar Usuario en Redes\n"
            "2️⃣0️⃣ `/exif` - Metadatos de Foto\n"
            "2️⃣1️⃣ `/amz_cookie` - Crear Cuenta/Cookie Amazon\n"
            "2️⃣2️⃣ `/sms_nuevos` - Ver nuevos de la hora (Owner)\n"
            "2️⃣3️⃣ `/sms_todos` - Ver todos los limpios (Owner)\n"
            "<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            "💡 <i>Página 2 de 2</i>"
        )
        kb_tools = [[InlineKeyboardButton("⬅️ Anterior Pág", callback_data='menu_tools', api_kwargs={"style": "primary"})], [InlineKeyboardButton("🚫 Back", callback_data='btn_back_main', api_kwargs={"style": "danger"})]]
        try: await query.message.edit_caption(caption=tools_text, reply_markup=InlineKeyboardMarkup(kb_tools), parse_mode='HTML')
        except: pass

    elif query.data == 'btn_back_main':
        caption = f"🦾 <b>{NOMBRE_BOT} | Command Panel</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n⚪ Gateways: 4 | Tools: 23\n⚪ Api Status: Online ✅\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔥 Bot Version: 1.3 ⚡️"
        keyboard = [[InlineKeyboardButton("⚡ Gateways", callback_data='menu_gateways', api_kwargs={"style": "primary"}), InlineKeyboardButton("⚙️ Tools", callback_data='menu_tools', api_kwargs={"style": "primary"})], [InlineKeyboardButton("📈 Updates ↗", url="https://t.me/tu_canal", api_kwargs={"style": "danger"})]]
        if es_admin(user.id): keyboard.append([InlineKeyboardButton("👑 Panel de Control", callback_data='owner_panel', api_kwargs={"style": "danger"})])
        try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass

# ============ HANDLE TEXT ============
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text.startswith('.'):
        partes_texto = text[1:].split(' ')
        cmd = partes_texto[0]
        context.args = partes_texto[1:]
        
        if cmd == 'gen':
            if context.args:
                arg_completo = " ".join(context.args).replace('/', '|')
                partes = arg_completo.split('|')
                cantidad = 10
                if len(partes) >= 5 and partes[-1].isdigit():
                    cantidad = min(int(partes[-1]), 50); partes = partes[:-1]
                ultimo_gen[update.effective_user.id] = {"arg": "|".join(partes), "cantidad": cantidad}
            await gen_cmd(update, context)
            
        elif cmd == 'me': await me_cmd(update, context)
        elif cmd == 'bin': await bin_cmd(update, context)
        elif cmd == 'cmds': await cmds_cmd(update, context)
        elif cmd == 'start': await start_cmd(update, context)
        elif cmd == 'check_gratis': await check_gratis_cmd(update, context)
        elif cmd in ['mass1', 'mss1']: await mss1_cmd(update, context)
        elif cmd == 'mislives': await mislives_cmd(update, context)
        elif cmd == 'setname': await setname_cmd(update, context)
        elif cmd == 'daily': await daily_cmd(update, context)
        elif cmd == 'buyvip': await buyvip_cmd(update, context)
        elif cmd == 'stealth': await stealth_cmd(update, context)
        elif cmd == 'dir': await dir_cmd(update, context)
        elif cmd == 'down': await down_cmd(update, context)
        elif cmd == 'ban': await ban_cmd(update, context)
        elif cmd == 'unban': await unban_cmd(update, context)
        elif cmd == 'ip': await ip_cmd(update, context)
        elif cmd == 'fake': await fake_cmd(update, context)
        elif cmd == 'info': await info_cmd(update, context)
        elif cmd == 'myip': await myip_cmd(update, context)
        elif cmd == 'risk': await risk_cmd(update, context)
        elif cmd == 'sms': await sms_menu_cmd(update, context)
        elif cmd == 'identity': await identity_cmd(update, context)
        elif cmd == 'user': await user_search_cmd(update, context)
        elif cmd == 'exif': await exif_cmd(update, context)
        elif cmd == 'amz_cookie': await amz_cookie_cmd(update, context)
        elif cmd == 'sms_nuevos': await sms_nuevos_cmd(update, context)
        elif cmd == 'sms_todos': await sms_todos_cmd(update, context)

# ============ ARRANQUE ============
async def post_init(application: Application) -> None:
    asyncio.create_task(descargar_worker())
    asyncio.create_task(monitor_nuevos_numeros(application))
    print("✅ Worker de descargas iniciado.")
    print("✅ Monitor de números iniciado (Recolección horaria).")

def main():
    init_db()
    global NOMBRE_BOT
    NOMBRE_BOT = obtener_nombre() 
    if NOMBRE_BOT == "Wuawuri Chk":
        NOMBRE_BOT = "Sukuna Chk"
        guardar_nombre(NOMBRE_BOT)
    
    threading.Thread(target=run_web_server, daemon=True).start()
    
    request = HTTPXRequest(connect_timeout=20.0, read_timeout=20.0)
    app = Application.builder().token(TOKEN).request(request).post_init(post_init).build()
    
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("cmds", cmds_cmd))
    app.add_handler(CommandHandler("me", me_cmd))
    app.add_handler(CommandHandler("bin", bin_cmd))
    app.add_handler(CommandHandler("gen", gen_cmd))
    app.add_handler(CommandHandler("check_gratis", check_gratis_cmd))
    app.add_handler(CommandHandler("mss1", mss1_cmd))
    app.add_handler(CommandHandler("mass1", mss1_cmd))
    app.add_handler(CommandHandler("mislives", mislives_cmd))
    app.add_handler(CommandHandler("setname", setname_cmd))
    app.add_handler(CommandHandler("daily", daily_cmd))
    app.add_handler(CommandHandler("buyvip", buyvip_cmd))
    app.add_handler(CommandHandler("stealth", stealth_cmd))
    app.add_handler(CommandHandler("dir", dir_cmd))
    app.add_handler(CommandHandler("down", down_cmd))
    app.add_handler(CommandHandler("ban", ban_cmd))
    app.add_handler(CommandHandler("unban", unban_cmd))
    app.add_handler(CommandHandler("ip", ip_cmd))
    app.add_handler(CommandHandler("fake", fake_cmd))
    app.add_handler(CommandHandler("info", info_cmd))
    app.add_handler(CommandHandler("myip", myip_cmd))
    app.add_handler(CommandHandler("risk", risk_cmd))
    app.add_handler(CommandHandler("sms", sms_menu_cmd))
    app.add_handler(CommandHandler("identity", identity_cmd))
    app.add_handler(CommandHandler("user", user_search_cmd))
    app.add_handler(CommandHandler("exif", exif_cmd))
    app.add_handler(CommandHandler("amz_cookie", amz_cookie_cmd))
    app.add_handler(CommandHandler("sms_nuevos", sms_nuevos_cmd))
    app.add_handler(CommandHandler("sms_todos", sms_todos_cmd))
    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CallbackQueryHandler(button_handler))
    
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_captcha))
    
    print("🌸 Bot Sukuna Chk iniciado (Versión 41.1 - España/IP USA).")
    try:
        app.run_polling()
    except Exception as e:
        print(f"❌ Error crítico en el bot: {e}")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
BOT DE TELEGRAM - SUKUNA CHK
Versión 41.8 - Pool con país + verificación admin + keys + doble crédito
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
import html
import tempfile
import uuid
import requests
import phonenumbers
import string
from collections import defaultdict
from phonenumbers import geocoder, carrier
from datetime import datetime, timedelta
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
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

try:
    from getanyaddress import generate as gaa_generate
    GAA_DISPONIBLE = True
except ImportError:
    GAA_DISPONIBLE = False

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

# ============ VARIABLES GLOBALES ============
bucle_principal = None
cola_descargas = asyncio.Queue()
archivos_audio = {}
cache_sms = {}
CACHE_TTL = 600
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
                        creditos INTEGER DEFAULT 0, ultimo_diario TEXT DEFAULT 'N/A',
                        creditos_gate INTEGER DEFAULT 0)''')
        try:
            c.execute("ALTER TABLE usuarios ADD COLUMN creditos_gate INTEGER DEFAULT 0")
        except: pass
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
        c.execute('''CREATE TABLE IF NOT EXISTS cuentas_pool (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        plataforma TEXT,
                        correo TEXT,
                        password TEXT,
                        aportado_por INTEGER,
                        fecha_aporte TEXT,
                        reclamado_por INTEGER DEFAULT 0,
                        fecha_reclamo TEXT DEFAULT 'N/A',
                        estado TEXT DEFAULT 'pendiente',
                        creditos_liberados INTEGER DEFAULT 0,
                        en_disputa INTEGER DEFAULT 0,
                        reportado_por INTEGER DEFAULT 0,
                        fecha_reporte TEXT DEFAULT 'N/A',
                        pais_cuenta TEXT DEFAULT 'N/A',
                        verificado_por INTEGER DEFAULT 0,
                        fecha_verificacion TEXT DEFAULT 'N/A')''')
        c.execute('''CREATE TABLE IF NOT EXISTS reportes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        cuenta_id INTEGER,
                        reportado_por INTEGER,
                        aportado_por INTEGER,
                        plataforma TEXT,
                        correo TEXT,
                        fecha_reporte TEXT,
                        estado TEXT DEFAULT 'pendiente',
                        resuelto_por INTEGER DEFAULT 0,
                        fecha_resolucion TEXT DEFAULT 'N/A')''')
        c.execute('''CREATE TABLE IF NOT EXISTS historial_reportes (
                        usuario_id INTEGER PRIMARY KEY,
                        total_reportes INTEGER DEFAULT 0,
                        reportes_confirmados INTEGER DEFAULT 0,
                        reportes_rechazados INTEGER DEFAULT 0)''')
        c.execute('''CREATE TABLE IF NOT EXISTS keys (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        key TEXT UNIQUE,
                        dias_vip INTEGER DEFAULT 0,
                        creditos_cuenta INTEGER DEFAULT 0,
                        creditos_gate INTEGER DEFAULT 0,
                        creada_por INTEGER,
                        fecha_creacion TEXT,
                        usada_por INTEGER DEFAULT 0,
                        fecha_uso TEXT DEFAULT 'N/A',
                        estado TEXT DEFAULT 'disponible')''')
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
        c.execute("SELECT id, nombre, username, es_vip, esta_baneado, crds_usadas, fecha_expiracion, creditos, ultimo_diario, creditos_gate FROM usuarios WHERE id = ?", (uid,))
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

def agregar_creditos_gate(uid, cantidad):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("UPDATE usuarios SET creditos_gate = creditos_gate + ? WHERE id = ?", (cantidad, uid))
        conn.commit()
    except: pass
    finally:
        if 'conn' in locals(): conn.close()

def quitar_creditos_gate(uid, cantidad):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("UPDATE usuarios SET creditos_gate = creditos_gate - ? WHERE id = ?", (cantidad, uid))
        conn.commit()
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

def generar_tarjetas(cant, bin_p, mes, año, cvv, solo_luhn=True):
    res = []
    intentos = 0
    max_intentos = cant * 20
    while len(res) < cant and intentos < max_intentos:
        intentos += 1
        m = mes.zfill(2) if mes and mes.isdigit() else str(random.randint(1, 12)).zfill(2)
        a = año if año and año.isdigit() else str(random.randint(25, 30))
        c_v = cvv.zfill(3) if cvv and cvv.lower() != 'rnd' and cvv.isdigit() else str(random.randint(100, 999))
        if 'x' in bin_p:
            n = bin_p
            for _ in range(n.count('x')):
                n = n.replace('x', str(random.randint(0, 9)), 1)
        else:
            n = bin_p + ''.join(str(random.randint(0, 9)) for _ in range(16 - len(bin_p))) if len(bin_p) < 16 else bin_p[:16]
        total = sum((int(d) * 2 - 9 if int(d) * 2 > 9 else int(d) * 2) if i % 2 == 1 else int(d) for i, d in enumerate(n[::-1]))
        n = n[:-1] + str((10 - (total % 10)) % 10)
        tarjeta = f"{n}|{m}|{a}|{c_v}"
        if solo_luhn:
            if luhn_check(n): res.append(tarjeta)
        else: res.append(tarjeta)
    return res

def get_rango(user_id, nombre):
    if es_owner(user_id): return f"👑 {nombre} » OWNER"
    if es_admin(user_id): return f"🛡️ {nombre} » ADMIN"
    if es_vip(user_id): return f"⭐ {nombre} » PREMIUM"
    return f"👤 {nombre} » FREE"

# ============ POOL DE CUENTAS ============
PLATAFORMAS_CUENTAS = ["Spotify", "Netflix", "Disney+", "HBO Max", "Prime Video",
                       "Crunchyroll", "Steam", "Epic Games", "Microsoft", "Adobe",
                       "Canva", "ChatGPT", "Duolingo", "Amazon", "Otro"]

COSTES_CUENTAS = {
    "Spotify":     {"aportar": 1, "reclamar": 2},
    "Netflix":     {"aportar": 5, "reclamar": 8},
    "Disney+":     {"aportar": 3, "reclamar": 5},
    "HBO Max":     {"aportar": 3, "reclamar": 5},
    "Prime Video": {"aportar": 2, "reclamar": 4},
    "Crunchyroll": {"aportar": 2, "reclamar": 3},
    "Steam":       {"aportar": 4, "reclamar": 6},
    "Epic Games":  {"aportar": 3, "reclamar": 5},
    "Microsoft":   {"aportar": 3, "reclamar": 5},
    "Adobe":       {"aportar": 5, "reclamar": 8},
    "Canva":       {"aportar": 2, "reclamar": 3},
    "ChatGPT":     {"aportar": 4, "reclamar": 6},
    "Duolingo":    {"aportar": 1, "reclamar": 2},
    "Amazon":      {"aportar": 3, "reclamar": 5},
    "Otro":        {"aportar": 1, "reclamar": 2},
}

def guardar_cuenta_pool(plataforma, correo, password, aportado_por, pais_cuenta="N/A"):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("""INSERT INTO cuentas_pool 
                     (plataforma, correo, password, aportado_por, fecha_aporte, estado, pais_cuenta)
                     VALUES (?, ?, ?, ?, ?, 'pendiente', ?)""",
                  (plataforma, correo, password, aportado_por, datetime.now().isoformat(), pais_cuenta))
        conn.commit(); return c.lastrowid
    except Exception as e:
        print(f"Error guardar cuenta: {e}"); return None
    finally:
        if 'conn' in locals(): conn.close()

def obtener_cuenta_disponible(plataforma, user_id):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("""SELECT id, correo, password, aportado_por, pais_cuenta FROM cuentas_pool
                     WHERE plataforma = ? AND estado = 'disponible' AND en_disputa = 0 AND aportado_por != ?
                     ORDER BY id ASC LIMIT 1""", (plataforma, user_id))
        return c.fetchone()
    except: return None
    finally:
        if 'conn' in locals(): conn.close()

def marcar_cuenta_reclamada(cuenta_id, user_id):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("UPDATE cuentas_pool SET estado = 'reclamada', reclamado_por = ?, fecha_reclamo = ? WHERE id = ?",
                  (user_id, datetime.now().isoformat(), cuenta_id))
        conn.commit(); return True
    except: return False
    finally:
        if 'conn' in locals(): conn.close()

def contar_cuentas_disponibles():
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT plataforma, COUNT(*) FROM cuentas_pool WHERE estado = 'disponible' AND en_disputa = 0 GROUP BY plataforma")
        return dict(c.fetchall())
    except: return {}
    finally:
        if 'conn' in locals(): conn.close()

def liberar_creditos_aportador(cuenta_id):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT aportado_por, plataforma, creditos_liberados FROM cuentas_pool WHERE id = ?", (cuenta_id,))
        row = c.fetchone()
        if not row: return False
        aportado_por, plataforma, liberados = row
        if liberados == 1: return False
        recompensa = COSTES_CUENTAS.get(plataforma, {}).get("aportar", 1)
        c.execute("UPDATE usuarios SET creditos = creditos + ? WHERE id = ?", (recompensa, aportado_por))
        c.execute("UPDATE cuentas_pool SET creditos_liberados = 1 WHERE id = ?", (cuenta_id,))
        conn.commit(); return True
    except: return False
    finally:
        if 'conn' in locals(): conn.close()

def crear_reporte(cuenta_id, reportado_por, aportado_por, plataforma, correo):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("""INSERT INTO reportes (cuenta_id, reportado_por, aportado_por, plataforma, correo, fecha_reporte)
                     VALUES (?, ?, ?, ?, ?, ?)""",
                  (cuenta_id, reportado_por, aportado_por, plataforma, correo, datetime.now().isoformat()))
        c.execute("UPDATE cuentas_pool SET en_disputa = 1, reportado_por = ?, fecha_reporte = ? WHERE id = ?",
                  (reportado_por, datetime.now().isoformat(), cuenta_id))
        conn.commit(); return True
    except: return False
    finally:
        if 'conn' in locals(): conn.close()

def contar_reportes_usuario(user_id):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT total_reportes, reportes_confirmados, reportes_rechazados FROM historial_reportes WHERE usuario_id = ?", (user_id,))
        row = c.fetchone()
        if row: return {"total": row[0], "confirmados": row[1], "rechazados": row[2]}
        return {"total": 0, "confirmados": 0, "rechazados": 0}
    except: return {"total": 0, "confirmados": 0, "rechazados": 0}
    finally:
        if 'conn' in locals(): conn.close()

def actualizar_historial_reporte(user_id, confirmado):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT usuario_id FROM historial_reportes WHERE usuario_id = ?", (user_id,))
        if not c.fetchone():
            c.execute("INSERT INTO historial_reportes (usuario_id) VALUES (?)", (user_id,))
        c.execute("UPDATE historial_reportes SET total_reportes = total_reportes + 1 WHERE usuario_id = ?", (user_id,))
        if confirmado:
            c.execute("UPDATE historial_reportes SET reportes_confirmados = reportes_confirmados + 1 WHERE usuario_id = ?", (user_id,))
        else:
            c.execute("UPDATE historial_reportes SET reportes_rechazados = reportes_rechazados + 1 WHERE usuario_id = ?", (user_id,))
        conn.commit(); return True
    except: return False
    finally:
        if 'conn' in locals(): conn.close()

# ============ KEYS ============
def generar_key():
    return f"SUKUNA-{uuid.uuid4().hex[:4].upper()}-{uuid.uuid4().hex[:4].upper()}"

def crear_key(dias_vip, creditos_cuenta, creditos_gate, creada_por):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        key = generar_key()
        c.execute("""INSERT INTO keys (key, dias_vip, creditos_cuenta, creditos_gate, creada_por, fecha_creacion)
                     VALUES (?, ?, ?, ?, ?, ?)""",
                  (key, dias_vip, creditos_cuenta, creditos_gate, creada_por, datetime.now().isoformat()))
        conn.commit(); return key
    except Exception as e:
        print(f"Error crear key: {e}"); return None
    finally:
        if 'conn' in locals(): conn.close()

def obtener_key(key):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT id, dias_vip, creditos_cuenta, creditos_gate, estado, usada_por FROM keys WHERE key = ?", (key,))
        return c.fetchone()
    except: return None
    finally:
        if 'conn' in locals(): conn.close()

def marcar_key_usada(key_id, user_id):
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("UPDATE keys SET estado = 'usada', usada_por = ?, fecha_uso = ? WHERE id = ?",
                  (user_id, datetime.now().isoformat(), key_id))
        conn.commit(); return True
    except: return False
    finally:
        if 'conn' in locals(): conn.close()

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
                if not shutil.which("ignorant"): return False
                resultado = subprocess.run(
                    ["ignorant", country_code, phone, "--only-used", "--no-color", "--no-clear"],
                    capture_output=True, text=True, timeout=20
                )
                return plataforma.lower() in resultado.stdout.lower()
            except: return False
        return await loop.run_in_executor(None, run_ignorant)
    except: return False

def _cancelar_sesion_sms(user_id):
    sesion_previa = sesiones_sms.pop(user_id, None)
    if sesion_previa and sesion_previa.get("task") and not sesion_previa["task"].done():
        sesion_previa["task"].cancel()

async def sms_menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not SMS_DISPONIBLE: return await update.message.reply_text("❌ El servicio de SMS no está disponible.")
    _cancelar_sesion_sms(user.id)
    datos = obtener_usuario(user.id)
    creditos_gate = datos[9] if datos and len(datos) > 9 else 0
    keyboard, row = [], []
    for nombre in PLATAFORMAS:
        row.append(InlineKeyboardButton(nombre, callback_data=f"sms_plat_{nombre}"))
        if len(row) == 2: keyboard.append(row); row = []
    if row: keyboard.append(row)
    keyboard.append([InlineKeyboardButton("❌ Cerrar", callback_data="sms_close")])
    await update.message.reply_text(
        f"📱 <b>{NOMBRE_BOT} | SMS Virtual</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"💰 <b>Coste:</b> 1 crédito de gate por número\n"
        f"💎 <b>Créditos gate:</b> {creditos_gate}\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ Selecciona la plataforma:",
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
                            if any(_sms_coincide_plataforma(m, plataforma) for m in historial): continue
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
    
    datos = obtener_usuario(user.id)
    creditos_gate = datos[9] if datos and len(datos) > 9 else 0
    if creditos_gate < 1:
        return await query.edit_message_text(
            f"❌ <b>Créditos de gate insuficientes</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Coste:</b> -1 crédito de gate\n"
            f"➤ <b>Tus créditos gate:</b> {creditos_gate}\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"💡 Canjea una key con /claim para obtener más.",
            parse_mode='HTML'
        )
    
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
                    guardar_numero_usado(temp_num); intentos += 1; continue
            except:
                intentos += 1; continue
            if plataforma in ["Amazon", "Instagram"]:
                await query.edit_message_text(f"⏳ Verificando si el número ya tiene cuenta de {plataforma}... (intento {intentos+1})")
                if await verificar_red_ignorant(temp_num, plataforma):
                    guardar_numero_usado(temp_num); intentos += 1; continue
            numero_elegido = temp_num; break
        if not numero_elegido:
            return await query.edit_message_text(
                f"⚠️ No se encontraron números limpios para {plataforma} en {pais}.\nIntenta con otro país o plataforma."
            )
        
        quitar_creditos_gate(user.id, 1)
        datos = obtener_usuario(user.id)
        creditos_gate_restantes = datos[9] if datos and len(datos) > 9 else 0
        
        guardar_numero_usado(numero_elegido)
        tiempo_inicio = time.time()
        info_numero = ""
        try:
            parsed = phonenumbers.parse(numero_elegido, None)
            if phonenumbers.is_valid_number(parsed):
                pais_num = geocoder.description_for_number(parsed, 'es') or 'Desconocido'
                operador = carrier.name_for_number(parsed, 'es') or 'Desconocido'
                info_numero = (
                    f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                    f"➤ <b>País real:</b> {pais_num}\n"
                    f"➤ <b>Operador:</b> {operador}\n"
                )
        except Exception as e: print(f"Error info número: {e}")
        texto = (
            f"📱 <b>{NOMBRE_BOT} | Número Asignado</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n➤ <b>País seleccionado:</b> {pais}\n"
            f"➤ <b>Número:</b> <code>{numero_elegido}</code>\n"
            f"{info_numero}"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"💰 <b>-1 crédito de gate</b>\n"
            f"💎 <b>Créditos gate restantes:</b> {creditos_gate_restantes}\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ Úsalo en <b>{plataforma}</b>.\n"
            f"➤ <b>El bot está escuchando (3 min)...</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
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
    chat_id = update.effective_chat.id if hasattr(update, 'effective_chat') and update.effective_chat else sesiones_sms.get(user_id, {}).get("chat_id")
    if not chat_id: return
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
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT numero, pais, plataforma FROM sms_limpios WHERE reportado = 0")
        rows = c.fetchall()
    except Exception as e:
        return await update.message.reply_text(f"❌ Error DB: {e}")
    finally:
        if 'conn' in locals(): conn.close()
    if not rows:
        return await update.message.reply_text("📭 No hay números nuevos recolectados en la última hora.")
    agrupados = defaultdict(list)
    for num, pais, plat in rows: agrupados[plat].append((num, pais))
    texto = f"📱 <b>{NOMBRE_BOT} | Números Recolectados (Última Hora)</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
    for plat, nums in agrupados.items():
        texto += f"🛒 <b>{plat}</b>\n"
        for n, p in nums: texto += f"  ➤ `{n}` ({p})\n"
    texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n⏳ <b>Total:</b> {len(rows)} números limpios."
    await update.message.reply_text(texto, parse_mode='HTML')

async def sms_todos_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not es_owner(user.id): return await update.message.reply_text("❌ Solo el Owner puede usar este comando.")
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT numero, pais, plataforma FROM sms_limpios")
        rows = c.fetchall()
    except Exception as e:
        return await update.message.reply_text(f"❌ Error DB: {e}")
    finally:
        if 'conn' in locals(): conn.close()
    if not rows:
        return await update.message.reply_text("📭 No hay números guardados en la base de datos.")
    agrupados = defaultdict(list)
    for num, pais, plat in rows: agrupados[plat].append((num, pais))
    texto = f"📊 <b>{NOMBRE_BOT} | Todos los Números Limpios</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
    for plat, nums in agrupados.items():
        texto += f"🛒 <b>{plat}</b>\n"
        for n, p in nums: texto += f"  ➤ `{n}` ({p})\n"
    texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n✅ <b>Total acumulado:</b> {len(rows)} números."
    await update.message.reply_text(texto, parse_mode='HTML')

# ============ MONITOR DE NÚMEROS ============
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
                                            tiene_historial = True; break
                                    if not tiene_historial: encontrados.append(num)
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
                        resumen[p] += 1; listado[plat].append((n, p))
                    texto = f"🔔 <b>Reporte Horario de Números Nuevos</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                    for p, cant in resumen.items(): texto += f"🌍 {p} | Nuevos: {cant}\n"
                    texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                    for plat, nums in listado.items():
                        texto += f"✅ <b>Limpios para {plat}:</b>\n"
                        for n, p in nums[:10]: texto += f"`{n}` ({p})\n"
                        if len(nums) > 10: texto += f"... y {len(nums)-10} más.\n"
                        texto += "\n"
                    texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n💡 <i>Usa /sms_todos para ver el historial completo.</i>"
                    try:
                        await app.bot.send_message(chat_id=OWNER_ID, text=texto, parse_mode='HTML')
                        c.execute("UPDATE sms_limpios SET reportado = 1 WHERE reportado = 0")
                        conn.commit()
                    except Exception as e: print(f"Error reporte: {e}")
                ultimo_reporte = time.time()
            conn.close()
        except Exception as e: print(f"Error en monitor: {e}")
        await asyncio.sleep(900)

# ============ CREADOR DE CUENTAS / COOKIES AMAZON ============
def cerrar_driver(driver):
    try:
        if driver is not None: driver.quit()
    except: pass

def _detectar_chromium():
    candidatos = ["/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable"]
    for c in candidatos:
        if os.path.exists(c): return c
    return shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome") or shutil.which("google-chrome-stable")

def proceso_selenium_amazon(update, context, client, numero_amazon, num_amazon_limpio, nombre, apellido, password, calle, ciudad, estado, zip_code, texto_datos):
    chat_id = update.effective_chat.id
    loop = bucle_principal
    if loop is None:
        print("Error: El bucle principal no está inicializado."); return
    driver = None
    captcha_path = None
    def send(msg, **kwargs):
        try:
            asyncio.run_coroutine_threadsafe(context.bot.send_message(chat_id=chat_id, text=msg, parse_mode='HTML', **kwargs), loop)
        except Exception as e: print(f"Error enviando mensaje: {e}")
    try:
        import undetected_chromedriver as uc
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.webdriver.chrome.service import Service
        from webdriver_manager.chrome import ChromeDriverManager
        from webdriver_manager.core.os_manager import ChromeType
        chromium_path = _detectar_chromium()
        if not chromium_path:
            send("❌ <b>Error: No se encontró el navegador Chromium en el servidor.</b>"); return
        try:
            driver_path = ChromeDriverManager(chrome_type=ChromeType.CHROMIUM).install()
            service = Service(driver_path)
        except Exception as e:
            send(f"❌ <b>Error al descargar chromedriver:</b> {e}"); return
        options = uc.ChromeOptions()
        options.add_argument('--headless=new')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-gpu')
        options.add_argument('--window-size=1280,800')
        options.add_argument('--disable-extensions')
        options.add_argument('--disable-software-rasterizer')
        options.add_argument('--disable-features=VizDisplayCompositor')
        options.add_argument('--blink-settings=imagesEnabled=false')
        options.binary_location = str(chromium_path)
        driver = uc.Chrome(options=options, service=service, browser_executable_path=str(chromium_path))
        driver.set_page_load_timeout(30)
        try:
            driver.get("https://www.amazon.es/ap/register?openid.pape.max_auth_age=0&openid.return_to=https%3A%2F%2Fwww.amazon.es%2F%3F_encoding%3DUTF8%26ref_%3Dnav_newcust&openid.identity=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0%2Fidentifier_select&openid.assoc_handle=esflex&openid.mode=checkid_setup&openid.claimed_id=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0%2Fidentifier_select&openid.ns=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0")
        except Exception:
            cerrar_driver(driver)
            send("❌ <b>Error: Amazon tardó demasiado en cargar (Timeout).</b>\nEs probable que la IP del servidor esté bloqueada o el servidor esté lento."); return
        wait = WebDriverWait(driver, 20)
        if "Sorry, we just need to make sure" in driver.page_source or "introduce los caracteres" in driver.page_source.lower():
            fd, captcha_path = tempfile.mkstemp(suffix=".png", prefix=f"captcha_{chat_id}_")
            os.close(fd)
            try: driver.save_screenshot(captcha_path)
            except Exception as e:
                send(f"❌ Error al guardar captcha: {e}"); cerrar_driver(driver); return
            try:
                with open(captcha_path, 'rb') as f:
                    asyncio.run_coroutine_threadsafe(
                        context.bot.send_photo(chat_id=chat_id, photo=f, caption="⚠️ <b>Amazon pide un Captcha.</b>\nEscribe el texto de la imagen en el chat.", parse_mode='HTML'), loop
                    )
            finally:
                try:
                    if captcha_path and os.path.exists(captcha_path): os.remove(captcha_path)
                except: pass
                captcha_path = None
            captchas_pendientes[chat_id] = {"event": threading.Event(), "solucion": None}
            captchas_pendientes[chat_id]["event"].wait(timeout=120)
            solucion = captchas_pendientes.get(chat_id, {}).get("solucion")
            captchas_pendientes.pop(chat_id, None)
            if not solucion:
                cerrar_driver(driver); send("❌ Tiempo de espera agotado para el Captcha."); return
            try:
                campo_captcha = driver.find_element(By.ID, "captchacharacters")
                campo_captcha.send_keys(solucion)
                driver.find_element(By.XPATH, "//button[@type='submit']").click()
                time.sleep(5)
            except Exception as e:
                cerrar_driver(driver); send(f"❌ Error al enviar el Captcha: {e}"); return
        send("⏳ Llenando formulario...")
        wait.until(EC.presence_of_element_located((By.ID, "ap_customer_name"))).send_keys(f"{nombre} {apellido}")
        try:
            campo_telefono = driver.find_element(By.ID, "ap_phone_number")
            campo_telefono.send_keys(num_amazon_limpio)
        except:
            try:
                link_telefono = driver.find_element(By.ID, "auth-show-password")
                link_telefono.click(); time.sleep(2)
                campo_telefono = driver.find_element(By.ID, "ap_phone_number")
                campo_telefono.send_keys(num_amazon_limpio)
            except:
                cerrar_driver(driver); send("❌ <b>Amazon no permite registrarse solo con teléfono.</b>"); return
        driver.find_element(By.ID, "ap_password").send_keys(password)
        driver.find_element(By.ID, "ap_password_check").send_keys(password)
        driver.find_element(By.ID, "continue").click()
        send("⏳ Esperando SMS de Amazon...")
        time.sleep(5)
        otp_code = None
        intentos_sms = 0
        while intentos_sms < 12:
            try:
                msgs = client.get_messages(numero_amazon) or []
                for m in msgs:
                    cuerpo = str(m.get("Messagebody", ""))
                    if "amazon" in str(m.get("FromNumber", "")).lower() or "amazon" in cuerpo.lower():
                        match = re.search(r'\b(\d{4,6})\b', cuerpo)
                        if match: otp_code = match.group(1); break
                if otp_code: break
            except: pass
            time.sleep(10); intentos_sms += 1
        if not otp_code:
            cerrar_driver(driver); send("❌ <b>No llegó el SMS a tiempo.</b>"); return
        send(f"⏳ SMS recibido (OTP: {otp_code}). Verificando...")
        try:
            campo_otp = wait.until(EC.presence_of_element_located((By.ID, "auth-mfa-otpcode")))
            campo_otp.send_keys(otp_code)
            driver.find_element(By.ID, "auth-signin-button").click()
            time.sleep(5)
            cookies = driver.get_cookies()
            cookie_string = "; ".join([f"{c['name']}={c['value']}" for c in cookies])
            cerrar_driver(driver)
            cookie_mostrar = cookie_string[:3800] + "..." if len(cookie_string) > 3800 else cookie_string
            mensaje_final = (
                f"✅ <b>¡CUENTA CREADA Y VERIFICADA!</b>\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"➤ <b>Número:</b> <code>{numero_amazon}</code>\n"
                f"➤ <b>Password:</b> <code>{password}</code>\n"
                f"➤ <b>Dirección:</b> {calle}, {ciudad}, {estado} {zip_code}\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"<b>COOKIE:</b>\n"
                f"<code>{cookie_mostrar}</code>"
            )
            send(mensaje_final)
        except Exception as e:
            cerrar_driver(driver); send(f"❌ <b>Error al ingresar OTP:</b> {e}")
    except Exception as e:
        cerrar_driver(driver); send(f"❌ Error crítico: {e}")
    finally:
        if captcha_path and os.path.exists(captcha_path):
            try: os.remove(captcha_path)
            except: pass

async def amz_cookie_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")
    if not SMS_DISPONIBLE: return await update.message.reply_text("❌ El servicio de SMS no está disponible.")
    msg = await update.message.reply_text("⏳ Iniciando proceso de registro en Amazon (Captcha Interactivo)...")
    from faker import Faker
    fake = Faker('en_US')
    nombre = fake.first_name(); apellido = fake.last_name()
    password = ''.join(random.choices(string.ascii_letters + string.digits, k=12)) + "!"
    calle = fake.street_address(); ciudad = fake.city(); estado = fake.state_abbr(); zip_code = fake.zipcode()
    try:
        client = TempNumberClient()
        loop = asyncio.get_running_loop()
        pais_num = "United States"
        def fetch_num():
            try:
                nums = client.get_numbers(country_name=pais_num) or []
                for item in nums:
                    num = _extraer_numero(item)
                    if num and not numero_ya_usado(num): return num
                return None
            except: return None
        numero_amazon = await loop.run_in_executor(None, fetch_num)
        if not numero_amazon:
            return await msg.edit_text("❌ No hay números disponibles en TempNumber para USA. Intenta más tarde.")
        guardar_numero_usado(numero_amazon)
        num_amazon_limpio = numero_amazon.replace('+', '').replace(' ', '').replace('-', '')
        await msg.edit_text("⏳ Número obtenido. Lanzando navegador en segundo plano... (Te avisaré cuando termine)", parse_mode='HTML')
        threading.Thread(
            target=proceso_selenium_amazon,
            args=(update, context, client, numero_amazon, num_amazon_limpio, nombre, apellido, password, calle, ciudad, estado, zip_code, "")
        ).start()
    except Exception as e:
        await msg.edit_text(f"❌ Error al preparar el proceso: {e}")

async def recibir_captcha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id in captchas_pendientes:
        captchas_pendientes[chat_id]["solucion"] = update.message.text
        captchas_pendientes[chat_id]["event"].set()
        await update.message.reply_text("✅ Solución recibida. Continuando...")
    else:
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
            tag = TAGS.get(tag_id, tag_id); datos[tag] = valor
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
                    await update.message.reply_photo(photo=f, caption=texto, parse_mode='HTML')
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
        html_text = response.text; encontrados = []
        patron = re.findall(r'<td[^>]*>([^<]+)</td>.*?<a[^>]*href="([^"]+)"[^>]*>', html_text, re.DOTALL)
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
    except Exception:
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

# ============ DIRECCIONES COHERENTES ============
async def dir_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")
    if not context.args:
        menu = f"⚡ <b>{NOMBRE_BOT} | Address Generator</b>\n➖➖➖➖➖➖➖➖➖➖\n➡️ Use: <code>/dir [country_code]</code>\n➖➖➖➖➖➖➖➖➖➖\n🇪🇸 ES │ 🇹🇷 TR │ 🇺🇸 US │ 🇳🇱 NL\n🇲🇽 MX │ 🇧🇪 BE │ 🇨🇴 CO │ 🇸🇪 SE\n🇦🇷 AR │ 🇳🇴 NO │ 🇧🇷 BR │ 🇫🇮 FI\n🇫🇷 FR │ 🇩🇰 DK │ 🇩🇪 DE │ 🇵🇱 PL\n🇮🇹 IT │ 🇬🇷 GR │ 🇬🇧 UK │ 🇵🇹 PT\n🇨🇦 CA │ 🇨🇭 CH │ 🇨🇱 CL │ 🇦🇹 AT\n🇯🇵 JP │ 🇰🇷 KR │ 🇨🇳 CN │ 🇷🇺 RU\n🇮🇳 IN │ 🇦🇺 AU │ 🇳🇿 NZ │ 🇮🇪 IE\n🇿🇦 ZA │ 🇸🇬 SG │ 🇲🇾 MY │ 🇵🇭 PH\n🇮🇩 ID │ 🇹🇭 TH │ 🇻🇳 VN │ 🇪🇬 EG\n🇸🇦 SA │ 🇦🇪 AE │ 🇮🇱 IL │ 🇨🇿 CZ\n🇭🇺 HU │ 🇷🇴 RO │ 🇧🇬 BG │ 🇭🇷 HR\n🇸🇰 SK │ 🇸🇮 SI │ 🇱🇹 LT │ 🇱🇻 LV\n🇪🇪 EE │ 🇺🇦 UA │ 🇵🇰 PK │ 🇧🇩 BD\n🇳🇬 NG │ 🇰🇪 KE │ 🇲🇦 MA"
        return await update.message.reply_text(menu, parse_mode='HTML')
    await ejecutar_generacion_dir(update, context, user, context.args[0].lower(), await update.message.reply_text("⏳ Generando..."))

async def ejecutar_generacion_dir(update: Update, context: ContextTypes.DEFAULT_TYPE, user, codigo, msg):
    locales = {
        'es': 'es_ES', 'tr': 'tr_TR', 'us': 'en_US', 'nl': 'nl_NL', 'mx': 'es_MX',
        'be': 'nl_BE', 'co': 'es_CO', 'se': 'sv_SE', 'ar': 'es_AR', 'no': 'no_NO',
        'br': 'pt_BR', 'fi': 'fi_FI', 'fr': 'fr_FR', 'dk': 'dk_DK', 'de': 'de_DE',
        'pl': 'pl_PL', 'it': 'it_IT', 'gr': 'el_GR', 'uk': 'en_GB', 'pt': 'pt_PT',
        'ca': 'en_CA', 'ch': 'de_CH', 'cl': 'es_CL', 'at': 'de_AT',
        'jp': 'ja_JP', 'kr': 'ko_KR', 'cn': 'zh_CN', 'tw': 'zh_TW',
        'ru': 'ru_RU', 'in': 'en_IN', 'au': 'en_AU', 'nz': 'en_NZ',
        'ie': 'en_IE', 'za': 'en_ZA', 'sg': 'en_SG', 'my': 'ms_MY',
        'ph': 'en_PH', 'id': 'id_ID', 'th': 'th_TH', 'vn': 'vi_VN',
        'eg': 'ar_EG', 'sa': 'ar_SA', 'ae': 'ar_AE', 'il': 'he_IL',
        'cz': 'cs_CZ', 'hu': 'hu_HU', 'ro': 'ro_RO', 'bg': 'bg_BG',
        'hr': 'hr_HR', 'sk': 'sk_SK', 'si': 'sl_SI', 'lt': 'lt_LT',
        'lv': 'lv_LV', 'ee': 'et_EE', 'ua': 'uk_UA', 'pk': 'en_PK',
        'bd': 'bn_BD', 'ng': 'en_NG', 'ke': 'en_KE', 'ma': 'fr_MA',
    }
    gaa_countries = {
        'us': 'US', 'uk': 'GB', 'ca': 'CA', 'au': 'AU', 'de': 'DE',
        'jp': 'JP', 'fr': 'FR', 'sg': 'SG', 'in': 'IN', 'br': 'BR',
        'es': 'ES', 'it': 'IT', 'nl': 'NL', 'kr': 'KR', 'mx': 'MX', 'ch': 'CH'
    }
    texto = None
    if GAA_DISPONIBLE and codigo in gaa_countries:
        try:
            addr = gaa_generate(gaa_countries[codigo], seed=f"{user.id}_{time.time()}")
            texto = (
                f"<a href='tg://user?id={user.id}'>{user.first_name}</a>\n"
                f"<code>.dir {codigo}</code>\n"
                f"⚡ <b>{NOMBRE_BOT} | Address</b>\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"➤ <b>País:</b> {codigo.upper()}\n"
                f"➤ <b>Dirección:</b> {addr.full_text}\n"
                f"➤ <b>Ciudad:</b> <code>{addr.city}</code>\n"
                f"➤ <b>Estado/Región:</b> <code>{addr.state}</code>\n"
                f"➤ <b>ZIP:</b> <code>{addr.postal}</code>\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"✅ <i>Dirección coherente (getanyaddress)</i>\n"
                f"〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
            )
        except Exception as e: print(f"Error getanyaddress: {e}")
    if not texto and codigo in locales:
        try:
            from faker import Faker
            fake = Faker(locales[codigo])
            try: nombre_pais = fake.current_country()
            except: nombre_pais = codigo.upper()
            direccion = fake.address().replace('\n', ', ')
            texto = (
                f"<a href='tg://user?id={user.id}'>{user.first_name}</a>\n"
                f"<code>.dir {codigo}</code>\n"
                f"⚡ <b>{NOMBRE_BOT} | Address</b>\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"➤ <b>País:</b> {nombre_pais}\n"
                f"➤ <b>Dirección:</b> {direccion}\n"
                f"➤ <b>Ciudad:</b> <code>{fake.city()}</code>\n"
                f"➤ <b>Teléfono:</b> <code>{fake.phone_number()}</code>\n"
                f"➤ <b>ZIP:</b> <code>{fake.postcode()}</code>\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"✅ <i>Dirección coherente (Faker {locales[codigo]})</i>\n"
                f"〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
            )
        except Exception as e: print(f"Error Faker locale: {e}")
    if not texto:
        try:
            from faker import Faker
            fake = Faker('en_US')
            direccion = fake.address().replace('\n', ', ')
            texto = (
                f"<a href='tg://user?id={user.id}'>{user.first_name}</a>\n"
                f"<code>.dir {codigo}</code>\n"
                f"⚡ <b>{NOMBRE_BOT} | Address</b>\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"➤ <b>País:</b> {codigo.upper()} <i>(genérico)</i>\n"
                f"➤ <b>Dirección:</b> {direccion}\n"
                f"➤ <b>Ciudad:</b> <code>{fake.city()}</code>\n"
                f"➤ <b>Teléfono:</b> <code>{fake.phone_number()}</code>\n"
                f"➤ <b>ZIP:</b> <code>{fake.postcode()}</code>\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"⚠️ <i>Este país no tiene locale específico. Dirección genérica.</i>\n"
                f"〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
            )
        except Exception as e:
            if msg: return await msg.edit_text(f"❌ Error: {e}")
            return
    kb = [[InlineKeyboardButton("🔄 Re-Gen", callback_data='btn_regen_dir')]]
    ultima_dir[user.id] = codigo
    try:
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
    bin_num = limpiar_numero(partes[0])[:6]
    info_bin = consultar_bin(bin_num)
    tarjetas = generar_tarjetas(cantidad, partes[0], partes[1] if len(partes) > 1 else None, partes[2] if len(partes) > 2 else None, partes[3] if len(partes) > 3 else None, solo_luhn=True)
    if not tarjetas:
        return await update.message.reply_text("❌ No se pudieron generar tarjetas válidas. Verifica el BIN.")
    texto = f"<a href='tg://user?id={user.id}'>{user.first_name}</a>\n<code>.gen {'|'.join(partes)}</code>\n⚡ <b>{NOMBRE_BOT} | CC Gen</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
    for t in tarjetas: texto += f"<code>{t}</code>\n"
    texto += f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ <b>Bin:</b> {bin_num}\n➤ <b>Info:</b> {info_bin.get('scheme', 'N/A').upper() if info_bin else 'N/A'}\n➤ <b>Issuer:</b> {info_bin.get('bank', 'N/A').upper() if info_bin else 'N/A'}\n➤ <b>Country:</b> {info_bin.get('country', 'N/A').upper() if info_bin else 'N/A'}\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n〰️ <b>Req By:</b> {get_rango(user.id, user.first_name)}"
    kb = [[InlineKeyboardButton("⚙️ Re-Gen", callback_data='btn_regen')]]
    await update.message.reply_text(texto, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')

# ============ APORTAR / RECLAMAR / REPORTAR ============
async def aportar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")
    context.user_data['flujo'] = None
    keyboard, row = [], []
    for plat in PLATAFORMAS_CUENTAS:
        recompensa = COSTES_CUENTAS.get(plat, {}).get("aportar", 1)
        row.append(InlineKeyboardButton(f"{plat} (+{recompensa})", callback_data=f"aportar_plat_{plat}"))
        if len(row) == 2: keyboard.append(row); row = []
    if row: keyboard.append(row)
    keyboard.append([InlineKeyboardButton("❌ Cancelar", callback_data="aportar_cancel")])
    await update.message.reply_text(
        f"📤 <b>{NOMBRE_BOT} | Aportar Cuenta</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"➤ Selecciona la plataforma que vas a aportar:\n"
        f"<i>Los créditos se dan cuando el admin verifique la cuenta.</i>",
        reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML'
    )

async def aportar_plataforma_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user = query.from_user
    plataforma = query.data.replace("aportar_plat_", "")
    if plataforma not in PLATAFORMAS_CUENTAS:
        return await query.edit_message_text("❌ Plataforma inválida.")
    recompensa = COSTES_CUENTAS.get(plataforma, {}).get("aportar", 1)
    context.user_data['flujo'] = {
        'tipo': 'aportar',
        'plataforma': plataforma,
        'recompensa': recompensa,
        'pais_cuenta': None,
        'correo': None,
        'paso': 'esperando_pais'
    }
    await query.edit_message_text(
        f"📤 <b>{NOMBRE_BOT} | Aportar {plataforma}</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"➤ <b>Recompensa:</b> +{recompensa} crédito(s)\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"🌍 <b>Envía el país donde fue creada la cuenta:</b>\n"
        f"<i>Ejemplo: Estados Unidos, México, España...</i>",
        parse_mode='HTML'
    )

async def aportar_recibir_pais(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    flujo = context.user_data.get('flujo')
    if not flujo or flujo.get('tipo') != 'aportar' or flujo.get('paso') != 'esperando_pais':
        return False
    pais = update.message.text.strip()
    if len(pais) < 2 or len(pais) > 40:
        await update.message.reply_text("❌ País inválido. Escribe un país válido (ej: Estados Unidos).")
        return True
    flujo['pais_cuenta'] = pais
    flujo['paso'] = 'esperando_correo'
    context.user_data['flujo'] = flujo
    await update.message.reply_text(
        f"✅ País recibido: <b>{pais}</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"✉️ <b>Ahora envía el correo de la cuenta:</b>",
        parse_mode='HTML'
    )
    return True

async def aportar_recibir_correo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    flujo = context.user_data.get('flujo')
    if not flujo or flujo.get('tipo') != 'aportar' or flujo.get('paso') != 'esperando_correo':
        return False
    correo = update.message.text.strip()
    if '@' not in correo or len(correo) < 5:
        await update.message.reply_text("❌ Correo inválido. Intenta de nuevo.")
        return True
    flujo['correo'] = correo
    flujo['paso'] = 'esperando_password'
    context.user_data['flujo'] = flujo
    await update.message.reply_text(
        f"✅ Correo recibido: <code>{correo}</code>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"🔑 <b>Ahora envía la contraseña:</b>",
        parse_mode='HTML'
    )
    return True

async def aportar_recibir_password(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    flujo = context.user_data.get('flujo')
    if not flujo or flujo.get('tipo') != 'aportar' or flujo.get('paso') != 'esperando_password':
        return False
    password = update.message.text.strip()
    if len(password) < 3:
        await update.message.reply_text("❌ Contraseña demasiado corta. Intenta de nuevo.")
        return True
    plataforma = flujo['plataforma']
    correo = flujo['correo']
    pais_cuenta = flujo.get('pais_cuenta', 'N/A')
    recompensa = flujo['recompensa']
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT id FROM cuentas_pool WHERE plataforma = ? AND correo = ? AND estado IN ('disponible','pendiente')", (plataforma, correo))
        if c.fetchone():
            conn.close()
            context.user_data['flujo'] = None
            await update.message.reply_text("⚠️ Esa cuenta ya está en el pool.")
            return True
        conn.close()
    except: pass
    cuenta_id = guardar_cuenta_pool(plataforma, correo, password, user.id, pais_cuenta)
    context.user_data['flujo'] = None
    if cuenta_id:
        await update.message.reply_text(
            f"✅ <b>Cuenta enviada para verificación</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n"
            f"➤ <b>País de la cuenta:</b> {pais_cuenta}\n"
            f"➤ <b>Correo:</b> <code>{correo}</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"⏳ <b>Estado:</b> Pendiente de verificación por admin\n"
            f"💰 <b>Créditos:</b> +{recompensa} se darán cuando el admin confirme",
            parse_mode='HTML'
        )
        texto_admin = (
            f"🆕 <b>NUEVA CUENTA PARA VERIFICAR</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n"
            f"➤ <b>País de la cuenta:</b> {pais_cuenta}\n"
            f"➤ <b>Correo:</b> <code>{correo}</code>\n"
            f"➤ <b>Contraseña:</b> <code>{password}</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Aportador:</b> <a href='tg://user?id={user.id}'>{user.first_name}</a> (ID: <code>{user.id}</code>)\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Recompensa:</b> +{recompensa} créditos\n"
            f"➤ <b>Cuenta ID:</b> <code>{cuenta_id}</code>"
        )
        kb_admin = [
            [InlineKeyboardButton("✅ Verificar y dar créditos", callback_data=f"admin_verif_ok_{cuenta_id}")],
            [InlineKeyboardButton("❌ Rechazar cuenta", callback_data=f"admin_verif_no_{cuenta_id}")]
        ]
        try:
            await context.bot.send_message(chat_id=OWNER_ID, text=texto_admin, reply_markup=InlineKeyboardMarkup(kb_admin), parse_mode='HTML')
        except: pass
    else:
        await update.message.reply_text("❌ Error al guardar la cuenta. Intenta de nuevo.")
    return True

async def reclamar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")
    disponibles = contar_cuentas_disponibles()
    if not disponibles:
        return await update.message.reply_text("📭 No hay cuentas disponibles para reclamar ahora mismo.")
    datos = obtener_usuario(user.id)
    creditos = datos[7] if datos else 0
    keyboard, row = [], []
    for plat, cant in disponibles.items():
        if cant > 0:
            costo = COSTES_CUENTAS.get(plat, {}).get("reclamar", 2)
            row.append(InlineKeyboardButton(f"{plat} ({cant}) -{costo}", callback_data=f"reclamar_{plat}"))
            if len(row) == 2: keyboard.append(row); row = []
    if row: keyboard.append(row)
    keyboard.append([InlineKeyboardButton("❌ Cerrar", callback_data="reclamar_close")])
    await update.message.reply_text(
        f"🎁 <b>{NOMBRE_BOT} | Reclamar Cuenta</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"💎 <b>Tus créditos cuenta:</b> {creditos}\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"➤ Selecciona la plataforma que quieres:",
        reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML'
    )

async def reclamar_plataforma_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user = query.from_user
    plataforma = query.data.replace("reclamar_", "")
    if esta_baneado(user.id): return await query.edit_message_text("🚫 Estás baneado.")
    datos = obtener_usuario(user.id)
    creditos = datos[7] if datos else 0
    costo = COSTES_CUENTAS.get(plataforma, {}).get("reclamar", 2)
    if creditos < costo:
        return await query.edit_message_text(
            f"❌ <b>Créditos de cuenta insuficientes</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n"
            f"➤ <b>Coste:</b> -{costo} créditos cuenta\n"
            f"➤ <b>Tus créditos cuenta:</b> {creditos}\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"💡 Aporta cuentas para ganar créditos con /aportar",
            parse_mode='HTML'
        )
    cuenta = obtener_cuenta_disponible(plataforma, user.id)
    if not cuenta:
        return await query.edit_message_text(
            f"⚠️ No hay cuentas disponibles de <b>{plataforma}</b> que puedas reclamar.\n"
            f"<i>(No puedes reclamar cuentas que tú mismo aportaste)</i>", parse_mode='HTML'
        )
    cuenta_id, correo, password, aportado_por, pais_cuenta = cuenta
    if marcar_cuenta_reclamada(cuenta_id, user.id):
        quitar_creditos(user.id, costo)
        datos = obtener_usuario(user.id)
        creditos_restantes = datos[7] if datos else 0
        texto = (
            f"🎉 <b>¡Cuenta Reclamada!</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n"
            f"➤ <b>País:</b> {pais_cuenta}\n"
            f"➤ <b>Correo:</b> <code>{correo}</code>\n"
            f"➤ <b>Contraseña:</b> <code>{password}</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"💰 <b>-{costo} créditos cuenta</b> gastados\n"
            f"💎 <b>Créditos restantes:</b> {creditos_restantes}\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"⚠️ <i>Si la cuenta no funciona, usa /reportar</i>"
        )
        await query.edit_message_text(texto, parse_mode='HTML')
        try:
            await context.bot.send_message(
                chat_id=aportado_por,
                text=f"🔔 <b>Tu cuenta fue reclamada</b>\n"
                     f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                     f"➤ <b>Plataforma:</b> {plataforma}\n"
                     f"➤ <b>País:</b> {pais_cuenta}\n"
                     f"➤ <b>Correo:</b> <code>{correo}</code>\n"
                     f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                     f"🎁 Gracias por aportar.",
                parse_mode='HTML'
            )
        except: pass
    else:
        await query.edit_message_text("❌ Error al reclamar la cuenta. Intenta de nuevo.")

async def reportar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Ve más despacio.")
    hist = contar_reportes_usuario(user.id)
    if hist["rechazados"] >= 3:
        return await update.message.reply_text(
            "🚫 Has hecho demasiados reportes falsos. No puedes reportar más cuentas.\n"
            "Contacta al admin si crees que es un error."
        )
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("""SELECT id, plataforma, correo FROM cuentas_pool 
                     WHERE reclamado_por = ? AND estado = 'reclamada' AND en_disputa = 0
                     ORDER BY fecha_reclamo DESC LIMIT 5""", (user.id,))
        cuentas = c.fetchall()
    except: cuentas = []
    finally:
        if 'conn' in locals(): conn.close()
    if not cuentas:
        return await update.message.reply_text("❌ No tienes cuentas reclamadas recientes para reportar.")
    keyboard = []
    for cid, plat, correo in cuentas:
        keyboard.append([InlineKeyboardButton(
            f"⚠️ Reportar {plat} ({correo[:15]}...)",
            callback_data=f"reportar_{cid}"
        )])
    keyboard.append([InlineKeyboardButton("❌ Cerrar", callback_data="reportar_close")])
    await update.message.reply_text(
        f"⚠️ <b>{NOMBRE_BOT} | Reportar Cuenta</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"➤ Selecciona la cuenta que no funciona:\n"
        f"<i>El admin revisará tu reporte antes de actuar.</i>",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='HTML'
    )

async def reportar_cuenta_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user = query.from_user
    cuenta_id = int(query.data.replace("reportar_", ""))
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("""SELECT plataforma, correo, aportado_por FROM cuentas_pool 
                     WHERE id = ? AND reclamado_por = ? AND estado = 'reclamada' AND en_disputa = 0""",
                  (cuenta_id, user.id))
        row = c.fetchone()
    except: row = None
    finally:
        if 'conn' in locals(): conn.close()
    if not row:
        return await query.edit_message_text("❌ Cuenta no válida o ya reportada.")
    plataforma, correo, aportado_por = row
    if crear_reporte(cuenta_id, user.id, aportado_por, plataforma, correo):
        await query.edit_message_text(
            f"⏳ <b>Reporte enviado</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n"
            f"➤ <b>Correo:</b> <code>{correo}</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"El admin revisará el caso.",
            parse_mode='HTML'
        )
        hist_b = contar_reportes_usuario(user.id)
        hist_a = contar_reportes_usuario(aportado_por)
        texto_admin = (
            f"⚠️ <b>NUEVO REPORTE DE CUENTA</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n"
            f"➤ <b>Correo:</b> <code>{correo}</code>\n"
            f"➤ <b>Aportador:</b> <a href='tg://user?id={aportado_por}'>{aportado_por}</a> "
            f"(reportes: {hist_a['total']}, confirmados: {hist_a['confirmados']})\n"
            f"➤ <b>Reclamador:</b> <a href='tg://user?id={user.id}'>{user.id}</a> "
            f"(reportes: {hist_b['total']}, confirmados: {hist_b['confirmados']}, rechazados: {hist_b['rechazados']})\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Cuenta ID:</b> <code>{cuenta_id}</code>"
        )
        kb_admin = [
            [InlineKeyboardButton("✅ Confirmar inválida", callback_data=f"admin_report_ok_{cuenta_id}")],
            [InlineKeyboardButton("❌ Rechazar reporte", callback_data=f"admin_report_no_{cuenta_id}")]
        ]
        try:
            await context.bot.send_message(chat_id=OWNER_ID, text=texto_admin, reply_markup=InlineKeyboardMarkup(kb_admin), parse_mode='HTML')
        except: pass
    else:
        await query.edit_message_text("❌ Error al crear el reporte.")

# ============ ADMIN VERIFICAR CUENTA ============
async def admin_verificar_cuenta(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if not es_admin(update.effective_user.id):
        return await query.answer("❌ No permisos.", show_alert=True)
    data = query.data
    if data.startswith("admin_verif_ok_"):
        cuenta_id = int(data.replace("admin_verif_ok_", ""))
        valida = True
    elif data.startswith("admin_verif_no_"):
        cuenta_id = int(data.replace("admin_verif_no_", ""))
        valida = False
    else: return
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT plataforma, correo, password, aportado_por, pais_cuenta FROM cuentas_pool WHERE id = ?", (cuenta_id,))
        row = c.fetchone()
    except: row = None
    finally:
        if 'conn' in locals(): conn.close()
    if not row:
        return await query.edit_message_text("❌ Cuenta no encontrada.")
    plataforma, correo, password, aportado_por, pais_cuenta = row
    recompensa = COSTES_CUENTAS.get(plataforma, {}).get("aportar", 1)
    if valida:
        try:
            conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
            c.execute("UPDATE cuentas_pool SET estado = 'disponible', verificado_por = ?, fecha_verificacion = ?, creditos_liberados = 1 WHERE id = ?",
                      (update.effective_user.id, datetime.now().isoformat(), cuenta_id))
            c.execute("UPDATE usuarios SET creditos = creditos + ? WHERE id = ?", (recompensa, aportado_por))
            conn.commit()
        except: pass
        finally:
            if 'conn' in locals(): conn.close()
        await query.edit_message_text(
            f"✅ <b>Cuenta verificada</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n"
            f"➤ <b>País:</b> {pais_cuenta}\n"
            f"➤ <b>Correo:</b> <code>{correo}</code>\n"
            f"➤ <b>Estado:</b> Disponible en el pool\n"
            f"➤ <b>Créditos otorgados:</b> +{recompensa} al aportador",
            parse_mode='HTML'
        )
        try:
            await context.bot.send_message(
                chat_id=aportado_por,
                text=f"✅ <b>Tu cuenta fue verificada</b>\n"
                     f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                     f"➤ <b>Plataforma:</b> {plataforma}\n"
                     f"➤ <b>País:</b> {pais_cuenta}\n"
                     f"➤ <b>Correo:</b> <code>{correo}</code>\n"
                     f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                     f"💰 <b>+{recompensa} crédito(s) cuenta otorgados</b>\n"
                     f"🎁 Ya está disponible para que otro usuario la reclame.",
                parse_mode='HTML'
            )
        except: pass
    else:
        try:
            conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
            c.execute("UPDATE cuentas_pool SET estado = 'rechazada', verificado_por = ?, fecha_verificacion = ? WHERE id = ?",
                      (update.effective_user.id, datetime.now().isoformat(), cuenta_id))
            conn.commit()
        except: pass
        finally:
            if 'conn' in locals(): conn.close()
        await query.edit_message_text(
            f"❌ <b>Cuenta rechazada</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n"
            f"➤ <b>País:</b> {pais_cuenta}\n"
            f"➤ <b>Correo:</b> <code>{correo}</code>\n"
            f"➤ <b>Estado:</b> Rechazada\n"
            f"➤ <b>Créditos:</b> No otorgados",
            parse_mode='HTML'
        )
        try:
            await context.bot.send_message(
                chat_id=aportado_por,
                text=f"❌ <b>Tu cuenta fue rechazada</b>\n"
                     f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                     f"➤ <b>Plataforma:</b> {plataforma}\n"
                     f"➤ <b>País:</b> {pais_cuenta}\n"
                     f"➤ <b>Correo:</b> <code>{correo}</code>\n"
                     f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                     f"⚠️ La cuenta no pasó la verificación.\n"
                     f"💰 No se otorgaron créditos.",
                parse_mode='HTML'
            )
        except: pass

async def admin_resolver_reporte(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if not es_admin(update.effective_user.id):
        return await query.answer("❌ No permisos.", show_alert=True)
    data = query.data
    if data.startswith("admin_report_ok_"):
        cuenta_id = int(data.replace("admin_report_ok_", ""))
        confirmado = True
    elif data.startswith("admin_report_no_"):
        cuenta_id = int(data.replace("admin_report_no_", ""))
        confirmado = False
    else: return
    try:
        conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
        c.execute("SELECT plataforma, correo, aportado_por, reportado_por FROM cuentas_pool WHERE id = ?", (cuenta_id,))
        row = c.fetchone()
    except: row = None
    finally:
        if 'conn' in locals(): conn.close()
    if not row:
        return await query.edit_message_text("❌ Cuenta no encontrada.")
    plataforma, correo, aportado_por, reportado_por = row
    if confirmado:
        try:
            conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
            costo = COSTES_CUENTAS.get(plataforma, {}).get("reclamar", 2)
            recompensa = COSTES_CUENTAS.get(plataforma, {}).get("aportar", 1)
            c.execute("UPDATE usuarios SET creditos = creditos + ? WHERE id = ?", (costo, reportado_por))
            c.execute("SELECT creditos_liberados FROM cuentas_pool WHERE id = ?", (cuenta_id,))
            liberados = c.fetchone()[0]
            if liberados == 1:
                c.execute("UPDATE usuarios SET creditos = MAX(0, creditos - ?) WHERE id = ?", (recompensa, aportado_por))
            c.execute("UPDATE cuentas_pool SET estado = 'reportada' WHERE id = ?", (cuenta_id,))
            c.execute("UPDATE reportes SET estado = 'confirmado', resuelto_por = ?, fecha_resolucion = ? WHERE cuenta_id = ? AND estado = 'pendiente'",
                      (update.effective_user.id, datetime.now().isoformat(), cuenta_id))
            conn.commit()
        except: pass
        finally:
            if 'conn' in locals(): conn.close()
        actualizar_historial_reporte(reportado_por, True)
        await query.edit_message_text(
            f"✅ <b>Reporte confirmado</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n"
            f"➤ <b>Correo:</b> <code>{correo}</code>\n"
            f"➤ Se devolvieron créditos al reclamador.\n"
            f"➤ Se revocaron créditos al aportador.\n"
            f"➤ Cuenta eliminada del pool.",
            parse_mode='HTML'
        )
        try:
            await context.bot.send_message(
                chat_id=reportado_por,
                text=f"✅ <b>Tu reporte fue confirmado</b>\n"
                     f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                     f"➤ <b>Plataforma:</b> {plataforma}\n"
                     f"➤ <b>Correo:</b> <code>{correo}</code>\n"
                     f"💰 Se te devolvieron los créditos.\n"
                     f"⚠️ La cuenta fue eliminada del pool.",
                parse_mode='HTML'
            )
        except: pass
        try:
            await context.bot.send_message(
                chat_id=aportado_por,
                text=f"⚠️ <b>Tu cuenta fue reportada como inválida</b>\n"
                     f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                     f"➤ <b>Plataforma:</b> {plataforma}\n"
                     f"➤ <b>Correo:</b> <code>{correo}</code>\n"
                     f"💰 Los créditos fueron revocados.\n"
                     f"⚠️ Si esto es un error, contacta al admin.",
                parse_mode='HTML'
            )
        except: pass
    else:
        try:
            conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
            c.execute("UPDATE cuentas_pool SET en_disputa = 0, reportado_por = 0 WHERE id = ?", (cuenta_id,))
            c.execute("UPDATE reportes SET estado = 'rechazado', resuelto_por = ?, fecha_resolucion = ? WHERE cuenta_id = ? AND estado = 'pendiente'",
                      (update.effective_user.id, datetime.now().isoformat(), cuenta_id))
            conn.commit()
        except: pass
        finally:
            if 'conn' in locals(): conn.close()
        actualizar_historial_reporte(reportado_por, False)
        await query.edit_message_text(
            f"❌ <b>Reporte rechazado</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Plataforma:</b> {plataforma}\n"
            f"➤ <b>Correo:</b> <code>{correo}</code>\n"
            f"➤ La cuenta se restauró en el pool.\n"
            f"➤ El reportador fue penalizado en su historial.",
            parse_mode='HTML'
        )
        try:
            await context.bot.send_message(
                chat_id=reportado_por,
                text=f"❌ <b>Tu reporte fue rechazado</b>\n"
                     f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                     f"➤ <b>Plataforma:</b> {plataforma}\n"
                     f"➤ <b>Correo:</b> <code>{correo}</code>\n"
                     f"⚠️ La cuenta fue restaurada en el pool.\n"
                     f"⚠️ Se registró el reporte falso en tu historial.",
                parse_mode='HTML'
            )
        except: pass

# ============ CREAR KEY / CLAIM ============
async def crearkey_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not es_owner(user.id):
        return await update.message.reply_text("❌ Solo el Owner puede usar este comando.")
    if not context.args or len(context.args) < 3:
        return await update.message.reply_text(
            "❌ Uso: <code>/crearkey DÍAS_VIP CRÉDITOS_CUENTA CRÉDITOS_GATE</code>\n\n"
            "Ejemplos:\n"
            "<code>/crearkey 30 500 100</code>\n"
            "<code>/crearkey 0 0 50</code>",
            parse_mode='HTML'
        )
    try:
        dias_vip = int(context.args[0])
        creditos_cuenta = int(context.args[1])
        creditos_gate = int(context.args[2])
    except ValueError:
        return await update.message.reply_text("❌ Los parámetros deben ser números enteros.")
    if dias_vip < 0 or creditos_cuenta < 0 or creditos_gate < 0:
        return await update.message.reply_text("❌ No puedes dar valores negativos.")
    key = crear_key(dias_vip, creditos_cuenta, creditos_gate, user.id)
    if key:
        await update.message.reply_text(
            f"✅ <b>Key creada correctamente</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"🔑 <b>Key:</b> <code>{key}</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Días VIP:</b> {dias_vip}\n"
            f"➤ <b>Créditos cuenta:</b> {creditos_cuenta}\n"
            f"➤ <b>Créditos gate:</b> {creditos_gate}\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"💡 El usuario la canjea con:\n"
            f"<code>/claim {key}</code>",
            parse_mode='HTML'
        )
    else:
        await update.message.reply_text("❌ Error al crear la key. Intenta de nuevo.")

async def claim_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id):
        return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id):
        return await update.message.reply_text("⏳ Ve más despacio.")
    if not context.args:
        return await update.message.reply_text(
            "❌ Uso: <code>/claim KEY</code>\n\n"
            "Ejemplo: <code>/claim SUKUNA-A3F9-B2C1</code>",
            parse_mode='HTML'
        )
    key = context.args[0].strip().upper()
    datos_key = obtener_key(key)
    if not datos_key:
        return await update.message.reply_text("❌ Key inválida o no existe.")
    key_id, dias_vip, creditos_cuenta, creditos_gate, estado, usada_por = datos_key
    if estado == 'usada':
        return await update.message.reply_text("⚠️ Esta key ya fue canjeada.")
    datos = obtener_usuario(user.id)
    if not datos:
        registrar_usuario(user.id, user.first_name, f"@{user.username}" if user.username else "N/A")
    if dias_vip > 0:
        try:
            conn = sqlite3.connect('bot_stats.db'); c = conn.cursor()
            fecha_exp = (datetime.now() + timedelta(days=dias_vip)).strftime("%Y-%m-%d %H:%M:%S")
            c.execute("UPDATE usuarios SET es_vip = 1, fecha_expiracion = ? WHERE id = ?", (fecha_exp, user.id))
            conn.commit()
        except: pass
        finally:
            if 'conn' in locals(): conn.close()
    if creditos_cuenta > 0:
        agregar_creditos(user.id, creditos_cuenta)
    if creditos_gate > 0:
        agregar_creditos_gate(user.id, creditos_gate)
    marcar_key_usada(key_id, user.id)
    datos_actualizados = obtener_usuario(user.id)
    creditos_actuales = datos_actualizados[7] if datos_actualizados else 0
    creditos_gate_actuales = datos_actualizados[9] if datos_actualizados and len(datos_actualizados) > 9 else 0
    texto = (
        f"🎉 <b>¡Key canjeada correctamente!</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"🔑 <b>Key:</b> <code>{key}</code>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
    )
    if dias_vip > 0:
        texto += f"⭐ <b>VIP:</b> +{dias_vip} días\n"
    if creditos_cuenta > 0:
        texto += f"💰 <b>Créditos cuenta:</b> +{creditos_cuenta}\n"
    if creditos_gate > 0:
        texto += f"🔓 <b>Créditos gate:</b> +{creditos_gate}\n"
    texto += (
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"📊 <b>Estado actual:</b>\n"
        f"➤ Créditos cuenta: {creditos_actuales}\n"
        f"➤ Créditos gate: {creditos_gate_actuales}"
    )
    await update.message.reply_text(texto, parse_mode='HTML')
    try:
        await context.bot.send_message(
            chat_id=OWNER_ID,
            text=f"🔔 <b>Key canjeada</b>\n"
                 f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                 f"➤ <b>Key:</b> <code>{key}</code>\n"
                 f"➤ <b>Usuario:</b> <a href='tg://user?id={user.id}'>{user.first_name}</a> (ID: <code>{user.id}</code>)\n"
                 f"➤ <b>VIP:</b> +{dias_vip} días\n"
                 f"➤ <b>Créditos cuenta:</b> +{creditos_cuenta}\n"
                 f"➤ <b>Créditos gate:</b> +{creditos_gate}",
            parse_mode='HTML'
        )
    except: pass

# ============ COMANDOS BÁSICOS ============
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    registrar_usuario(user.id, user.first_name, f"@{user.username}" if user.username else "N/A")
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if es_owner(user.id): rango, color = "👑 Fundador", "🟣"
    elif es_admin(user.id): rango, color = "🛡️ Admin", "🔵"
    elif es_vip(user.id): rango, color = "⭐ VIP", "🟡"
    else: rango, color = "👤 Free", "⚪"
    datos = obtener_usuario(user.id)
    creditos = datos[7] if datos else 0
    creditos_gate = datos[9] if datos and len(datos) > 9 else 0
    caption = (
        f"╔══════════════════════════════╗\n"
        f"║   🌸 <b>{NOMBRE_BOT.upper()}</b> 🌸   ║\n"
        f"╚══════════════════════════════╝\n\n"
        f"✨ <b>Bienvenido, {user.first_name}</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
        f"{color} <b>Rango:</b> {rango}\n"
        f"💰 <b>Créditos cuenta:</b> <code>{creditos}</code>\n"
        f"🔓 <b>Créditos gate:</b> <code>{creditos_gate}</code>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n\n"
        f"🚀 <b>¿Qué puedes hacer?</b>\n"
        f"➤ Generar tarjetas · Consultar BIN\n"
        f"➤ OSINT · SMS virtual · Descargas\n"
        f"➤ Identidades falsas · EXIF · y más\n\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"👉 Pulsa <b>/cmds</b> para abrir el panel interactivo."
    )
    keyboard = [
        [InlineKeyboardButton("📰 Canal", url="https://t.me/tu_canal"), InlineKeyboardButton("📈 Updates", url="https://t.me/tu_canal")],
        [InlineKeyboardButton("⚡ Abrir Panel", callback_data="menu_gateways")]
    ]
    try: await update.message.reply_photo(photo=START_IMAGE, caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
    except: await update.message.reply_text(caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')

async def cmds_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    caption = f"🦾 <b>{NOMBRE_BOT} | Command Panel</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n⚪ Gateways: 4 | Tools: 30\n⚪ Api Status: Online ✅\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔥 Bot Version: 1.8 ⚡️"
    keyboard = [
        [InlineKeyboardButton("⚡ Gateways", callback_data='menu_gateways'), InlineKeyboardButton("⚙️ Tools", callback_data='menu_tools')],
        [InlineKeyboardButton("📰 References ↗", url="https://t.me/tu_canal"), InlineKeyboardButton("🆓 Free Group ↗", url="https://t.me/tu_grupo")],
        [InlineKeyboardButton("📈 Updates ↗", url="https://t.me/tu_canal"), InlineKeyboardButton("💸 Buy Sukuna ↗", url="https://t.me/tu_contacto")]
    ]
    if es_admin(user.id): keyboard.append([InlineKeyboardButton("👑 Panel de Control", callback_data='owner_panel')])
    try: await update.message.reply_photo(photo=START_IMAGE, caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
    except: await update.message.reply_text(caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')

async def me_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    datos = obtener_usuario(user.id) or (user.id, user.first_name, "N/A", 0, 0, 0, "N/A", 0, "N/A", 0)
    uid, nombre, username, es_vip_val, baneado, crds, expiracion, creditos, ultimo_diario, creditos_gate = datos
    rol = "FUNDADOR" if es_owner(uid) else "ADMIN" if es_admin(uid) else "USER"
    texto = (
        f"🦾 <b>{NOMBRE_BOT} | User Info</b> ⛈\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"🔘 <b>User:</b> {nombre} (<code>{uid}</code>)\n"
        f"🔘 <b>Username:</b> {username}\n"
        f"🔘 <b>Plan:</b> {'PREMIUM ⭐' if es_vip_val else 'FREE'} | Role: {rol}\n"
        f"🔘 <b>Status:</b> {'BANNED 🚫' if baneado else 'ACTIVE 🟢'}\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"💰 <b>Créditos cuenta:</b> {creditos}\n"
        f"🔓 <b>Créditos gate:</b> {creditos_gate}\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"🔥 <b>Bot Version:</b> 1.8 ⛈"
    )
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
    await update.message.reply_text("✅ Has reclamado **10 créditos cuenta**.")

async def buyvip_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    datos = obtener_usuario(user.id)
    if not datos or datos[7] < 100: return await update.message.reply_text(f"❌ Necesitas 100 créditos cuenta.")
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
    datos = obtener_usuario(user.id)
    creditos_gate = datos[9] if datos and len(datos) > 9 else 0
    if creditos_gate < 1:
        return await update.message.reply_text("❌ Necesitas al menos 1 crédito de gate. Canjea una key con /claim")
    if not context.args or len(context.args[0].split('|')) != 4:
        return await update.message.reply_text("❌ Uso: `.check_gratis NUM|MES|AÑO|CVV`")
    p = context.args[0].split('|')
    quitar_creditos_gate(user.id, 1)
    texto = (
        f"🦾 <b>{NOMBRE_BOT} | Validación</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"➤ <b>Número:</b> <code>{p[0]}</code>\n"
        f"➤ <b>Resultado:</b> {'✅ VÁLIDA' if luhn_check(limpiar_numero(p[0])) else '❌ INVÁLIDA'}\n"
        f"➤ <b>Tipo:</b> {detectar_tipo(limpiar_numero(p[0]))}\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"💎 <b>Créditos gate restantes:</b> {creditos_gate - 1}"
    )
    await update.message.reply_text(texto, parse_mode='HTML')

async def mss1_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if esta_baneado(user.id): return await update.message.reply_text("🚫 Estás baneado.")
    if not check_rate_limit(user.id): return await update.message.reply_text("⏳ Límite alcanzado.")
    datos = obtener_usuario(user.id)
    creditos_gate = datos[9] if datos and len(datos) > 9 else 0
    if creditos_gate < 1:
        return await update.message.reply_text("❌ Necesitas al menos 1 crédito de gate. Canjea una key con /claim")
    tarjetas = []
    if update.message.reply_to_message:
        tarjetas.extend(re.findall(r'(\d{15,16}\|\d{1,2}\|\d{2,4}\|\d{3,4})', update.message.reply_to_message.text or ""))
    if context.args:
        tarjetas.extend(re.findall(r'(\d{15,16}\|\d{1,2}\|\d{2,4}\|\d{3,4})', " ".join(context.args)))
    if not tarjetas:
        return await update.message.reply_text("❌ Responde a un mensaje o escribe tarjetas.")
    tarjetas = list(set(tarjetas))[:50]
    msg = await update.message.reply_text(f"⏳ Verificando {len(tarjetas)}...")
    lives = [t for t in tarjetas if luhn_check(t.split('|')[0])]
    for l in lives:
        guardar_live(l, user.id)
    quitar_creditos_gate(user.id, 1)
    texto = (
        f"🦾 <b>{NOMBRE_BOT} | Masivo</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"✅ <b>LIVES ({len(lives)}):</b>\n"
    )
    for l in lives:
        texto += f"`{l}`\n"
    texto += (
        f"\n❌ <b>DEAD:</b> {len(tarjetas) - len(lives)}\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"💎 <b>Créditos gate restantes:</b> {creditos_gate - 1}"
    )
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
    caption = (
        f"👑 <b>{NOMBRE_BOT} | Fundador Panel</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"👥 Usuarios: <b>{total}</b>\n"
        f"⭐ VIPs: <b>{vips}</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>"
    )
    keyboard = [
        [InlineKeyboardButton("👥 Gestionar Usuarios", callback_data='admin_users_0')],
        [InlineKeyboardButton("🔑 Generar Keys", callback_data='admin_keys_menu')],
        [InlineKeyboardButton("📢 Broadcast", callback_data='admin_broadcast')],
        [InlineKeyboardButton("🚫 Cerrar", callback_data='btn_back_main')]
    ]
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
        keyboard.append([InlineKeyboardButton(f"{'❌ Quitar' if vip else '⭐ Dar'} VIP", callback_data=f"admin_{'unvip' if vip else 'setvip'}_{u_id}")])
    nav = []
    if page > 0: nav.append(InlineKeyboardButton("⬅️", callback_data=f'admin_users_{page-1}'))
    if offset + limit < total: nav.append(InlineKeyboardButton("➡️", callback_data=f'admin_users_{page+1}'))
    if nav: keyboard.append(nav)
    keyboard.append([InlineKeyboardButton("🔙 Volver", callback_data='owner_panel')])
    try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
    except: pass

async def admin_toggle_vip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer("✅ Hecho")
    if not es_admin(update.effective_user.id): return
    data = query.data.split('_'); cambiar_vip(int(data[2]), 1 if data[1] == 'setvip' else 0)
    await admin_list_users(update, context)

async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_admin(update.effective_user.id) or not context.args: return await update.message.reply_text("❌ Uso: `/broadcast <msg>`")
    msg = html.escape(' '.join(context.args))
    msg_espera = await update.message.reply_text("⏳ Enviando...")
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

# ============ PANEL DE KEYS ============
async def admin_keys_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if not es_admin(update.effective_user.id):
        return await query.answer("❌ No permisos.", show_alert=True)
    caption = (
        f"🔑 <b>{NOMBRE_BOT} | Panel de Keys</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"➤ Selecciona el tipo de key que quieres crear:\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"⭐ <b>VIP + Créditos</b> → días VIP + créditos cuenta\n"
        f"💰 <b>Solo Créditos</b> → solo créditos cuenta\n"
        f"🔓 <b>Solo Gate</b> → solo créditos gate\n"
        f"🎁 <b>Key completa</b> → días VIP + créditos cuenta + créditos gate"
    )
    keyboard = [
        [InlineKeyboardButton("⭐ VIP + Créditos", callback_data='admin_key_vip')],
        [InlineKeyboardButton("💰 Solo Créditos", callback_data='admin_key_creditos')],
        [InlineKeyboardButton("🔓 Solo Gate", callback_data='admin_key_gate')],
        [InlineKeyboardButton("🎁 Key completa", callback_data='admin_key_completa')],
        [InlineKeyboardButton("🔙 Volver", callback_data='owner_panel')]
    ]
    try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
    except: await query.message.reply_text(caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')

async def admin_key_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    if not es_admin(update.effective_user.id):
        return await query.answer("❌ No permisos.", show_alert=True)
    tipo = query.data.replace("admin_key_", "")
    context.user_data['key_tipo'] = tipo
    context.user_data['key_paso'] = 'esperando_valores'
    
    if tipo == 'vip':
        texto = (
            f"⭐ <b>Crear Key VIP + Créditos</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ Envía los valores en formato:\n"
            f"<code>DÍAS_VIP CRÉDITOS_CUENTA</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"<b>Ejemplo:</b> <code>30 500</code>\n"
            f"<i>Escribe los valores en el chat.</i>"
        )
    elif tipo == 'creditos':
        texto = (
            f"💰 <b>Crear Key Solo Créditos</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ Envía los valores en formato:\n"
            f"<code>CRÉDITOS_CUENTA</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"<b>Ejemplo:</b> <code>500</code>\n"
            f"<i>Escribe los valores en el chat.</i>"
        )
    elif tipo == 'gate':
        texto = (
            f"🔓 <b>Crear Key Solo Gate</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ Envía los valores en formato:\n"
            f"<code>CRÉDITOS_GATE</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"<b>Ejemplo:</b> <code>100</code>\n"
            f"<i>Escribe los valores en el chat.</i>"
        )
    elif tipo == 'completa':
        texto = (
            f"🎁 <b>Crear Key Completa</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ Envía los valores en formato:\n"
            f"<code>DÍAS_VIP CRÉDITOS_CUENTA CRÉDITOS_GATE</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"<b>Ejemplo:</b> <code>30 500 100</code>\n"
            f"<i>Escribe los valores en el chat.</i>"
        )
    else:
        return await query.edit_message_text("❌ Tipo inválido.")
    
    try: await query.edit_message_text(texto, parse_mode='HTML')
    except: await query.message.reply_text(texto, parse_mode='HTML')

async def admin_key_recibir_valores(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not es_admin(user.id): return False
    if context.user_data.get('key_paso') != 'esperando_valores': return False
    tipo = context.user_data.get('key_tipo')
    texto = update.message.text.strip()
    partes = texto.split()
    try:
        if tipo == 'vip':
            if len(partes) != 2: raise ValueError()
            dias_vip, creditos_cuenta, creditos_gate = int(partes[0]), int(partes[1]), 0
        elif tipo == 'creditos':
            if len(partes) != 1: raise ValueError()
            dias_vip, creditos_cuenta, creditos_gate = 0, int(partes[0]), 0
        elif tipo == 'gate':
            if len(partes) != 1: raise ValueError()
            dias_vip, creditos_cuenta, creditos_gate = 0, 0, int(partes[0])
        elif tipo == 'completa':
            if len(partes) != 3: raise ValueError()
            dias_vip, creditos_cuenta, creditos_gate = int(partes[0]), int(partes[1]), int(partes[2])
        else:
            return False
        if dias_vip < 0 or creditos_cuenta < 0 or creditos_gate < 0:
            raise ValueError()
    except:
        await update.message.reply_text("❌ Formato inválido. Intenta de nuevo o pulsa /cmds para cancelar.")
        return True
    
    key = crear_key(dias_vip, creditos_cuenta, creditos_gate, user.id)
    context.user_data['key_paso'] = None
    context.user_data['key_tipo'] = None
    
    if key:
        texto_resp = (
            f"✅ <b>Key creada correctamente</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"🔑 <b>Key:</b> <code>{key}</code>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"➤ <b>Días VIP:</b> {dias_vip}\n"
            f"➤ <b>Créditos cuenta:</b> {creditos_cuenta}\n"
            f"➤ <b>Créditos gate:</b> {creditos_gate}\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"💡 El usuario la canjea con:\n"
            f"<code>/claim {key}</code>"
        )
        kb = [
            [InlineKeyboardButton("🔄 Crear otra", callback_data='admin_keys_menu')],
            [InlineKeyboardButton("🔙 Volver al panel", callback_data='owner_panel')]
        ]
        await update.message.reply_text(texto_resp, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')
    else:
        await update.message.reply_text("❌ Error al crear la key. Intenta de nuevo.")
    return True

# ============ BOTONES ============
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    user = query.from_user

    if query.data.startswith('aportar_plat_'):
        await aportar_plataforma_selected(update, context)
        return
    if query.data == 'aportar_cancel':
        context.user_data['flujo'] = None
        try: await query.message.delete()
        except: pass
        return

    if query.data.startswith('reactivar_'):
        partes = query.data.split('_')
        if len(partes) >= 4:
            numero = partes[1]; plataforma = partes[2]; pais = partes[3].replace('_', ' ')
            sesion = sesiones_sms.get(user.id)
            if sesion and sesion.get("task") and not sesion["task"].done():
                return await query.answer("⏳ Ya está activo.", show_alert=True)
            await query.answer("🔄 Reactivando escucha por 3 min...", show_alert=True)
            tiempo_inicio = time.time()
            info_numero = ""
            try:
                parsed = phonenumbers.parse(numero, None)
                if phonenumbers.is_valid_number(parsed):
                    pais_num = geocoder.description_for_number(parsed, 'es') or 'Desconocido'
                    operador = carrier.name_for_number(parsed, 'es') or 'Desconocido'
                    info_numero = (
                        f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                        f"➤ <b>País real:</b> {pais_num}\n"
                        f"➤ <b>Operador:</b> {operador}\n"
                    )
            except: pass
            texto = (
                f"📱 <b>{NOMBRE_BOT} | Escucha Reactivada</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"➤ <b>Plataforma:</b> {plataforma}\n➤ <b>País:</b> {pais}\n"
                f"➤ <b>Número:</b> <code>{numero}</code>\n"
                f"{info_numero}"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"➤ <b>El bot está escuchando de nuevo (3 min)...</b>\n"
            )
            kb = [[InlineKeyboardButton("🔄 Reactivar de Nuevo", callback_data=f"reactivar_{numero}_{plataforma}_{partes[3]}")]]
            try: await query.edit_message_text(texto, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')
            except: await query.message.reply_text(texto, reply_markup=InlineKeyboardMarkup(kb), parse_mode='HTML')
            task = asyncio.create_task(escuchar_sms(update, context, numero, plataforma, pais, tiempo_inicio, user.id))
            sesiones_sms[user.id] = {"pais": pais, "numero": numero, "task": task, "chat_id": update.effective_chat.id}
            task.add_done_callback(lambda _t, uid=user.id: sesiones_sms.pop(uid, None))
            return

    if query.data.startswith('sms_plat_'): await sms_platform_selected(update, context)
    elif query.data.startswith('sms_pais_'): await sms_country_selected(update, context)
    elif query.data == 'sms_back':
        _cancelar_sesion_sms(user.id)
        keyboard, row = [], []
        for nombre in PLATAFORMAS:
            row.append(InlineKeyboardButton(nombre, callback_data=f"sms_plat_{nombre}"))
            if len(row) == 2: keyboard.append(row); row = []
        if row: keyboard.append(row)
        keyboard.append([InlineKeyboardButton("❌ Cerrar", callback_data="sms_close")])
        try: await query.message.edit_text(f"📱 <b>{NOMBRE_BOT} | SMS Virtual</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━━</code>\n➤ Selecciona la plataforma:", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass
    elif query.data == 'sms_close':
        _cancelar_sesion_sms(user.id)
        try: await query.message.delete()
        except: pass

    elif query.data.startswith('reclamar_') and query.data != 'reclamar_close':
        await reclamar_plataforma_selected(update, context)
    elif query.data == 'reclamar_close':
        try: await query.message.delete()
        except: pass

    elif query.data.startswith('reportar_') and query.data != 'reportar_close':
        await reportar_cuenta_selected(update, context)
    elif query.data == 'reportar_close':
        try: await query.message.delete()
        except: pass

    elif query.data.startswith('admin_verif_ok_') or query.data.startswith('admin_verif_no_'):
        await admin_verificar_cuenta(update, context)
    elif query.data.startswith('admin_report_ok_') or query.data.startswith('admin_report_no_'):
        await admin_resolver_reporte(update, context)

    elif query.data == 'admin_keys_menu':
        await admin_keys_menu(update, context)
    elif query.data.startswith('admin_key_') and query.data != 'admin_keys_menu':
        await admin_key_selected(update, context)

    elif query.data == 'btn_regen_dir':
        codigo = ultima_dir.get(user.id)
        if not codigo: return await query.message.reply_text("❌ Usa .dir primero.")
        await ejecutar_generacion_dir(update, context, user, codigo, None)
    elif query.data == 'btn_regen':
        datos = ultimo_gen.get(user.id)
        if not datos: return await query.message.reply_text("❌ Usa .gen primero.")
        partes = datos["arg"].split('|')
        tarjetas = generar_tarjetas(datos["cantidad"], partes[0], partes[1] if len(partes) > 1 else None, partes[2] if len(partes) > 2 else None, partes[3] if len(partes) > 3 else None, solo_luhn=True)
        if not tarjetas:
            return await query.message.reply_text("❌ No se pudieron generar tarjetas válidas.")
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
        keyboard = [[InlineKeyboardButton("🔙 Volver", callback_data='owner_panel')]]
        try: await query.message.edit_caption(caption=texto_instruccion, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass
    elif query.data.startswith('admin_users_'): await admin_list_users(update, context)
    elif query.data.startswith('admin_setvip_') or query.data.startswith('admin_unvip_'): await admin_toggle_vip(update, context)

    elif query.data == 'menu_gateways':
        caption = f"🦾 <b>{NOMBRE_BOT} | Gateways</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 Active: 4 🟩\n🔘 Inactive: 0 ❌\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>"
        keyboard = [[InlineKeyboardButton("🔘 Auth", callback_data='gw_auth'), InlineKeyboardButton("🔘 Charge", callback_data='gw_charge')], [InlineKeyboardButton("🆓 Free Gate", callback_data='gw_free')], [InlineKeyboardButton("🚫 Back", callback_data='btn_back_main')]]
        try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass
    elif query.data == 'gw_auth':
        caption = f"🦾 <b>{NOMBRE_BOT} | Auth</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>Braintree</b> | ON ✅\n   ➤ <code>.check_braintree ...</code>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>Stripe</b> | ON ✅\n   ➤ <code>.check_stripe ...</code>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>Free Gate</b> | ON ✅\n   ➤ <code>.check_gratis ...</code>"
        keyboard = [[InlineKeyboardButton("🚫 Back", callback_data='menu_gateways')]]
        try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass
    elif query.data == 'gw_charge':
        caption = f"🦾 <b>{NOMBRE_BOT} | Charge</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>Stripe $1</b> | ON ✅\n   ➤ <code>.check_stripe ...</code>"
        keyboard = [[InlineKeyboardButton("🚫 Back", callback_data='menu_gateways')]]
        try: await query.message.edit_caption(caption=caption, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except: pass
    elif query.data == 'gw_free':
        caption = f"🦾 <b>{NOMBRE_BOT} | Free Gate</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔘 <b>Luhn</b> | ON ✅\n   ➤ <code>.check_gratis ...</code>"
        keyboard = [[InlineKeyboardButton("🚫 Back", callback_data='menu_gateways')]]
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
        kb_tools = [[InlineKeyboardButton("Siguiente Pág ➡️", callback_data='menu_tools_2')], [InlineKeyboardButton("🚫 Back", callback_data='btn_back_main')]]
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
            "2️⃣4️⃣ `/aportar` - Aportar cuenta al pool\n"
            "2️⃣5️⃣ `/reclamar` - Reclamar cuenta disponible\n"
            "2️⃣6️⃣ `/reportar` - Reportar cuenta inválida\n"
            "2️⃣7️⃣ `/crearkey` - Crear key (Owner)\n"
            "2️⃣8️⃣ `/claim` - Canjear key\n"
            "<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            "💡 <i>Página 2 de 2</i>"
        )
        kb_tools = [[InlineKeyboardButton("⬅️ Anterior Pág", callback_data='menu_tools')], [InlineKeyboardButton("🚫 Back", callback_data='btn_back_main')]]
        try: await query.message.edit_caption(caption=tools_text, reply_markup=InlineKeyboardMarkup(kb_tools), parse_mode='HTML')
        except: pass

    elif query.data == 'btn_back_main':
        caption = f"🦾 <b>{NOMBRE_BOT} | Command Panel</b>\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n⚪ Gateways: 4 | Tools: 30\n⚪ Api Status: Online ✅\n<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n🔥 Bot Version: 1.8 ⚡️"
        keyboard = [[InlineKeyboardButton("⚡ Gateways", callback_data='menu_gateways'), InlineKeyboardButton("⚙️ Tools", callback_data='menu_tools')], [InlineKeyboardButton("📈 Updates ↗", url="https://t.me/tu_canal")]]
        if es_admin(user.id): keyboard.append([InlineKeyboardButton("👑 Panel de Control", callback_data='owner_panel')])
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
        elif cmd == 'aportar': await aportar_cmd(update, context)
        elif cmd == 'reclamar': await reclamar_cmd(update, context)
        elif cmd == 'reportar': await reportar_cmd(update, context)
        elif cmd == 'crearkey': await crearkey_cmd(update, context)
        elif cmd == 'claim': await claim_cmd(update, context)
        else: await update.message.reply_text("❌ Comando no reconocido. Usa /cmds para ver la lista.")
        return

    if context.user_data.get('key_paso') == 'esperando_valores':
        if await admin_key_recibir_valores(update, context):
            return

    flujo = context.user_data.get('flujo')
    if flujo and flujo.get('tipo') == 'aportar':
        if flujo.get('paso') == 'esperando_pais':
            await aportar_recibir_pais(update, context); return
        elif flujo.get('paso') == 'esperando_correo':
            await aportar_recibir_correo(update, context); return
        elif flujo.get('paso') == 'esperando_password':
            await aportar_recibir_password(update, context); return

    chat_id = update.effective_chat.id
    if chat_id in captchas_pendientes:
        await recibir_captcha(update, context)
        return

# ============ ARRANQUE ============
async def post_init(application: Application) -> None:
    global bucle_principal
    bucle_principal = asyncio.get_running_loop()
    asyncio.create_task(descargar_worker())
    asyncio.create_task(monitor_nuevos_numeros(application))
    print("✅ Worker de descargas iniciado.")
    print("✅ Monitor de números iniciado.")
    print("✅ Bucle principal guardado.")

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
    app.add_handler(CommandHandler("aportar", aportar_cmd))
    app.add_handler(CommandHandler("reclamar", reclamar_cmd))
    app.add_handler(CommandHandler("reportar", reportar_cmd))
    app.add_handler(CommandHandler("crearkey", crearkey_cmd))
    app.add_handler(CommandHandler("claim", claim_cmd))
    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, recibir_captcha))
    print("🌸 Bot Sukuna Chk iniciado (Versión 41.8 - Pool con país + verificación + keys + doble crédito).")
    try:
        app.run_polling()
    except Exception as e:
        print(f"❌ Error crítico en el bot: {e}")

if __name__ == "__main__":
    main()

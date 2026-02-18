#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
config.py - Configuración central del bot Tigo (REORGANIZADO)
"""

import os
from datetime import datetime

# ============================================================
#  TOKENS Y IDS - BOTS Y USUARIOS
# ============================================================
BOT_TOKEN = "8481211127:AAEZjSRKsDfNsylpe3wJMD8tYBXgS6rNZgs"
ADMIN_ID = 6317586539  # Tu ID de admin

TELEGRAM_BOT_TOKEN = "8462838789:AAHKqBX12MJJ7B1tfesh4WemjLva4NoB1bg"
TELEGRAM_CHAT_ID = "6317586539"
GMAIL_USER = "alexgenio2221@gmail.com"
GMAIL_APP_PASSWORD = "isgozvehickojebr"
# ============================================================
#  CREDENCIALES TIGO
# ============================================================
# Usuario y contraseña (FIJOS - Sin cambios)
TIGO_USER = "0985139979"
TIGO_PASSWORD = "0612"

# URLs de Tigo (FIJOS - Sin cambios)
TIGO_BASE_URL_LOGIN = "https://py-prod-identity-backend.py.tigomoney.io"
TIGO_BASE_URL_API = "https://nwallet.py.tigomoney.io"

# API Keys para diferentes endpoints
TIGO_API_KEY = "rqt5y3XnRI6FM17kKuENR53J2DUTTOM35djPZl6I"  # Para operaciones generales
TIGO_API_KEY_LOGIN = "JjKPsTXMRJ2T3HFyhtaDX9iQkb7M7ZKc2kwP54TL"  # Para login antiguo
TIGO_API_KEY_AUTH = "rmvRcn4NUN7GtPwTsFFrX1zHfwhQJgYg1hnOHhjU"  # Para OTP (wallet)

# Configuración de red
PROXY_CONFIG = {
    'http': 'http://customer-zgfast_zBdZq-cc-US:Gamehag2025_@pr.oxylabs.io:7777',
    'https': 'http://customer-zgfast_zBdZq-cc-US:Gamehag2025_@pr.oxylabs.io:7777'
}

REQUEST_TIMEOUT = 120

# Token duration
TOKEN_DURATION_MINUTES = 10

# ============================================================
#  ARCHIVOS DE DATOS
# ============================================================
DATA_DIR = "data"
KEYS_FILE = f"{DATA_DIR}/keys_database.json"
USERS_FILE = f"{DATA_DIR}/users_database.json"
PACKAGES_CACHE_FILE = f"{DATA_DIR}/packages_cache.json"
HISTORY_FILE = f"{DATA_DIR}/historial_recargas.json"
FAILED_ORDERS_FILE = f"{DATA_DIR}/failed_orders.json"

# ============================================================
#  CONFIGURACIÓN DE LOGS
# ============================================================
LOG_DIR = "logs"
LOG_FILE = f"{LOG_DIR}/bot.log"
ERROR_FILE = f"{LOG_DIR}/errors.log"
HTTP_LOG_FILE = f"{LOG_DIR}/http_requests.log"
LOG_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'

# ============================================================
#  CONFIGURACIÓN DE ÓRDENES Y RECARGAS
# ============================================================
MAX_ORDER_ATTEMPTS = 10
ORDER_CHECK_INTERVAL = 4  # segundos
MAX_RETRY_ATTEMPTS = 3
ORDER_COOLDOWN_SECONDS = 65
MAX_ORDER_TRACKING_TIME = 45

# ============================================================
#  LÍMITES
# ============================================================
MIN_PACK_PRICE = 1000
MAX_PACK_PRICE = 500000

# ============================================================
#  ESTADOS DE CONVERSACIÓN
# ============================================================
(WAITING_DESTINATION, 
 WAITING_CATEGORY,
 WAITING_PACKAGE, 
 WAITING_CONFIRM,
 ADMIN_KEY_AMOUNT,
 ADMIN_KEY_DAYS) = range(6)

# ============================================================
#  CATEGORÍAS DE PAQUETES
# ============================================================
PACKAGE_CATEGORIES = {
    "DATOS": ["Internet", "Datos", "MB", "GB"],
    "VOZ": ["Minutos", "Llamadas", "Voz"],
    "SMS": ["Mensajes", "SMS"],
    "COMBOS": ["Combo", "Pack", "Todo"],
    "OTROS": []
}

# ============================================================
#  MENSAJES
# ============================================================
MESSAGES = {
    'welcome_admin': """👋 ¡Hola Admin {name}!

🚀 *SISTEMA DE RECARGAS TIGO PY*
━━━━━━━━━━━━━━━━━

Comandos de Admin:
- /generar_clave MONTO DIAS
- /ver_usuarios
- /ver_claves
- /stats
- /actualizar_paquetes

Comandos de Usuario:
- /recarga - Nueva recarga
- /activar CLAVE
- /misaldo
- /historial
- /ayuda""",

    'welcome_user': """👋 ¡Hola {name}!

🚀 *SISTEMA DE RECARGAS TIGO PY*
━━━━━━━━━━━━━━━━━

🔑 Clave activa: `{key}`
💰 Saldo disponible: Gs. {balance:,}

Comandos disponibles:
- /recarga - Nueva recarga
- /misaldo - Ver tu saldo
- /historial - Tus recargas
- /ayuda - Ver ayuda""",

    'welcome_no_key': """👋 ¡Hola {name}!

🔑 *ACCESO REQUERIDO*
━━━━━━━━━━━━━━━━━

Para usar este bot necesitas una clave.

Usa: /activar TUCLAVE
Ejemplo: `/activar ABC123XYZ456`""",

    'recharge_start': """📱 *NUEVA RECARGA TIGO*
━━━━━━━━━━━━━━━━━

Ingresa el número de destino:
(10 dígitos, ej: 0981234567)

_Escribe /cancelar para salir_""",

    'select_category': """📦 *CATEGORÍAS DISPONIBLES*
━━━━━━━━━━━━━━━━━

Selecciona el tipo de paquete que deseas:""",

    'select_package': """📱 *PAQUETES {category}*
━━━━━━━━━━━━━━━━━

Selecciona el paquete a recargar:""",

    'recharge_confirm': """📋 *CONFIRMAR RECARGA*
━━━━━━━━━━━━━━━━━

📱 Destino: *{destination}*
📦 Paquete: *{package_name}*
💰 Precio: *Gs. {amount:,}*
📝 Descripción: {description}
⏰ Validez: {validity}

¿Confirmar recarga?""",

    'processing': """⏳ *PROCESANDO RECARGA*
━━━━━━━━━━━━━━━━━

Por favor espera mientras procesamos tu solicitud...

Estado: {status}""",

    'recharge_success': """✅ *RECARGA EXITOSA*
━━━━━━━━━━━━━━━━━

📱 Destino: {destination}
📦 Paquete: {package_name}
💰 Monto: Gs. {amount:,}
🆔 Orden: `{order_id}`
🆔 Transacción: `{transaction_id}`

¡Recarga completada con éxito!""",

    'recharge_failed': """❌ *RECARGA FALLIDA*
━━━━━━━━━━━━━━━━━

Error: {error}

Por favor intenta nuevamente o contacta al administrador.""",

    'recharge_cooldown': """⏱️ *ESPERA REQUERIDA*
━━━━━━━━━━━━━━━━━

{error}

Por seguridad, debes esperar antes de hacer otra recarga al mismo número."""
}

# ============================================================
#  FUNCIONES HELPER
# ============================================================
def ensure_directories():
    """Crea los directorios necesarios si no existen"""
    for directory in [LOG_DIR, DATA_DIR]:
        if not os.path.exists(directory):
            os.makedirs(directory)

def get_timestamp():
    """Retorna timestamp actual en formato ISO"""
    return datetime.now().isoformat()

# Crear directorios al importar
ensure_directories()
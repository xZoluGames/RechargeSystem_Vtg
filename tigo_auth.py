#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tigo_auth.py - Autenticación con Tigo Money (OTP por Gmail)
Versión adaptada desde el listener de Telegram
"""

import requests
import json
import time
import logging
import re
import uuid
import imaplib
import email
from datetime import datetime, timedelta
from typing import Optional, Dict
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ================================
# CONFIGURACIÓN LOCAL
# ================================
from config import (
    TIGO_USER,
    TIGO_PASSWORD,
    TIGO_BASE_URL_LOGIN,
    TIGO_API_KEY,
    TIGO_API_KEY_AUTH,
    TOKEN_DURATION_MINUTES,
    PROXY_CONFIG,
    REQUEST_TIMEOUT,
    GMAIL_USER,
    GMAIL_APP_PASSWORD
)

logger = logging.getLogger(__name__)
http_logger = logging.getLogger('http_requests')

if not http_logger.handlers:
    http_handler = logging.FileHandler('logs/http_requests.log', encoding='utf-8')
    http_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
    http_logger.addHandler(http_handler)
    http_logger.setLevel(logging.INFO)


# ============================================================
# 📩 GMAIL OTP LISTENER (mejorado con reenvío automático y validación de antigüedad)
# ============================================================
class GmailOTPListener:
    
    def __init__(self, user: str, app_password: str, resend_callback=None):
        """
        :param user: Gmail
        :param app_password: App Password (sin espacios)
        :param resend_callback: función para reenviar OTP si no llega a tiempo
        """
        self.user = user
        self.app_password = app_password
        self.resend_callback = resend_callback
        self.max_email_age = 290           # en segundos
        self.resend_interval = 290        # en segundos
        self.check_interval = 5           # intervalo entre lecturas
        self.last_resend_time = time.time()


        # trackea el último UID leído para no reprocesar
        self.last_uid = 0
    def _connect(self):
        mail = imaplib.IMAP4_SSL("imap.gmail.com")
        mail.login(self.user, self.app_password)
        return mail

    def _extract_otp(self, text: str) -> Optional[str]:
        """Busca un código OTP de 6 dígitos en el cuerpo del correo."""
        if not text:
            return None
        match = re.search(r'(\d{6})\s+es\s+el\s+cod', text, re.IGNORECASE)
        if match:
            return match.group(1)
        match = re.search(r'\b(\d{6})\b', text)
        return match.group(1) if match else None

    def _is_recent(self, msg) -> bool:
        """Verifica que el correo sea más reciente que self.max_email_age."""
        date_tuple = email.utils.parsedate_tz(msg.get("Date"))
        if not date_tuple:
            return False
        msg_timestamp = email.utils.mktime_tz(date_tuple)
        age = time.time() - msg_timestamp
        return age <= self.max_email_age



    def wait_for_otp(self) -> Optional[str]:
        """
        Espera un OTP en Gmail:
        - Espera 5s iniciales para dar tiempo a que llegue el correo.
        - Intenta usar el último OTP recibido (aunque ya esté en bandeja).
        - Si no hay OTP válido, reenvía y espera un correo nuevo.
        - Si ocurre un RESPONSE 403, espera 5 minutos y reintenta en bucle.
        """
        logger.info("=" * 80)
        logger.info(f"📬 Escuchando Gmail para OTP ({self.user})")
        logger.info("=" * 80)

        # 1) Espera inicial
        logger.info("⏳ Esperando 280 segundos antes de iniciar búsqueda de OTP…")
        time.sleep(200)

        while True:
            try:
                mail = self._connect()
                mail.select("inbox")

                # Buscar mensajes ordenados por fecha descendente
                status, data = mail.search(None, "ALL")
                mail_ids = data[0].split()
                if not mail_ids:
                    mail.logout()
                    time.sleep(self.check_interval)
                    continue

                # Tomar el último mensaje
                latest_id = mail_ids[-1]
                status, data = mail.fetch(latest_id, "(RFC822)")
                raw_email = data[0][1]
                msg = email.message_from_bytes(raw_email)

                # Extraer cuerpo
                email_body = ""
                if msg.is_multipart():
                    for part in msg.walk():
                        if part.get_content_type() == "text/plain":
                            email_body += part.get_payload(decode=True).decode(errors="ignore")
                else:
                    email_body = msg.get_payload(decode=True).decode(errors="ignore")

                otp = self._extract_otp(email_body)
                if otp:
                    logger.info(f"✅ OTP detectado: {otp}")
                    mail.logout()
                    return otp
                else:
                    logger.warning("⚠️ Último correo no contenía OTP válido")

                mail.logout()

                # Si no hay OTP válido → reenviar y esperar uno nuevo
                logger.info("📨 Reenviando OTP y esperando correo nuevo…")
                if self.resend_callback:
                    try:
                        self.resend_callback()
                    except Exception as e:
                        logger.error(f"🚨 Error al reenviar OTP: {e}")

                # Esperar a que llegue un nuevo correo
                time.sleep(self.check_interval)

            except requests.HTTPError as e:
                if e.response.status_code == 403:
                    logger.warning("🚫 RESPONSE 403 detectado. Esperando 5 minutos antes de reintentar…")
                    time.sleep(300)  # 5 minutos
                    continue
                else:
                    logger.error(f"🚨 Error HTTP inesperado: {e}")
                    time.sleep(5)
            except Exception as e:
                logger.error(f"🚨 Error leyendo Gmail: {str(e)}")
                time.sleep(5)

# ============================================================
# 🟡 TIGO AUTH
# ============================================================
class TigoAuth:
    PHONE = "0985139979"
    PASSWORD = "0612"
    IDENTITY_HOST = "py-prod-identity-backend.py.tigomoney.io"
    WALLET_HOST = "nwallet.py.tigomoney.io"
    IDENTITY_API_KEY = "H6Uk74mroet8szORwv5uDvrGPfAbhQjo"
    WALLET_API_KEY = "rmvRcn4NUN7GtPwTsFFrX1zHfwhQJgYg1hnOHhjU"
    DEVICE_CODE = "Fj7V0f6zKsg"
    NAMESPACE_APP = "com.juvo.tigomoney"
    BUILD_APP = "81010001"
    VERSION_APP = "8.1.1"

    def __init__(self):
        self.id_token = None
        self.token_expires_at = None
        self.uuid = None

        self.base_url_login = TIGO_BASE_URL_LOGIN
        self.proxies = PROXY_CONFIG
        self.timeout = REQUEST_TIMEOUT

        self.session = requests.Session()
        self.session.proxies = self.proxies

        # ✅ Cambiado: ahora escucha Gmail en vez de Telegram
        self.gmail = GmailOTPListener(
    GMAIL_USER,
    GMAIL_APP_PASSWORD,
    resend_callback=self._step2_request_otp  # 👈 reenvía automáticamente
)

        self.base_headers = {
            "User-Agent": "Dart/3.5 (dart:io)",
            "Accept": "*/*",
            "Accept-Encoding": "gzip",
            "Content-Type": "application/json; charset=utf-8",
            "x-namespace-app": self.NAMESPACE_APP,
            "x-build-app": self.BUILD_APP,
            "x-version-app": self.VERSION_APP
        }

    def _log_request(self, method, url, headers, payload=None):
        http_logger.info(f"{'='*60}\n{method} {url}\n{headers}\n{json.dumps(payload, indent=2) if payload else ''}")

    def _log_response(self, status_code, headers, body):
        http_logger.info(f"RESPONSE {status_code}\n{headers}\n{body[:500]}\n{'='*60}")

    # Paso 1: Validar cuenta
    def _step1_validate_account(self) -> bool:
        try:
            url = f"https://{self.IDENTITY_HOST}/auth/validation/{self.PHONE}"
            headers = self.base_headers.copy()
            headers["Host"] = self.IDENTITY_HOST
            headers["x-api-key"] = self.IDENTITY_API_KEY
            self._log_request("GET", url, headers)
            r = self.session.get(url, headers=headers, verify=False, timeout=self.timeout)
            self._log_response(r.status_code, r.headers, r.text)
            if r.status_code == 200:
                data = r.json()
                self.uuid = data.get("uuid")
                return bool(self.uuid)
        except Exception as e:
            logger.error(f"Error validando cuenta: {e}")
        return False

    # Paso 2: Solicitar OTP
    def _step2_request_otp(self) -> bool:
        try:
            url = f"https://{self.WALLET_HOST}/utilities/v1-0-0-0/utils/otp"
            headers = self.base_headers.copy()
            headers["Host"] = self.WALLET_HOST
            headers["x-api-key"] = self.WALLET_API_KEY
            payload = {
                "phone": f"+{self.PHONE}",
                "userName": "Test2",
                "chanel": "phone",
                "deviceCode": self.DEVICE_CODE,
                "otpType": "registro",
                "otp_length": "6"
            }
            self._log_request("POST", url, headers, payload)
            r = self.session.post(url, headers=headers, json=payload, verify=False, timeout=self.timeout)
            self._log_response(r.status_code, r.headers, r.text)
            return r.status_code == 200
        except Exception as e:
            logger.error(f"Error solicitando OTP: {e}")
        return False

    # Paso 3: Validar OTP
    def _step3_validate_otp(self, otp: str) -> bool:
        try:
            url = f"https://{self.WALLET_HOST}/utilities/v1-0-0-0/utils/otp?otp={otp}&phone={self.PHONE}&channel=phone"
            headers = self.base_headers.copy()
            headers["Host"] = self.WALLET_HOST
            headers["x-api-key"] = self.WALLET_API_KEY
            self._log_request("GET", url, headers)
            r = self.session.get(url, headers=headers, verify=False, timeout=self.timeout)
            self._log_response(r.status_code, r.headers, r.text)
            return r.status_code == 200 and r.json().get("validCode") is True
        except Exception as e:
            logger.error(f"Error validando OTP: {e}")
        return False

    # Paso 4: Obtener token
    def _step4_get_bearer_token(self) -> bool:
        try:
            url = f"https://{self.IDENTITY_HOST}/auth/loginWithDevice"
            headers = self.base_headers.copy()
            headers["Host"] = self.IDENTITY_HOST
            headers["x-api-key"] = self.IDENTITY_API_KEY
            payload = {
                "username": self.PHONE,
                "password": self.PASSWORD,
                "uuid": self.uuid,
                "imei": str(uuid.uuid4()),
                "model": "Iphone"
            }
            self._log_request("POST", url, headers, payload)
            r = self.session.post(url, headers=headers, json=payload, verify=False, timeout=self.timeout)
            self._log_response(r.status_code, r.headers, r.text)
            if r.status_code == 200:
                data = r.json()
                token = data.get("token_aws") or data.get("access_token")
                if token:
                    self.id_token = token
                    expires_in = data.get("expires_in", 6000)
                    self.token_expires_at = datetime.now() + timedelta(seconds=expires_in - 300)
                    return True
        except Exception as e:
            logger.error(f"Error obteniendo token: {e}")
        return False

    # Flujo completo
    def _authenticate_with_otp(self) -> bool:
        if not self._step1_validate_account():
            return False
        if not self._step2_request_otp():
            return False
        otp = self.gmail.wait_for_otp()
        if not otp or not self._step3_validate_otp(otp):
            return False
        return self._step4_get_bearer_token()

    # Público
    def is_token_valid(self):
        return self.id_token and self.token_expires_at and datetime.now() < self.token_expires_at

    def login(self):
        return self._authenticate_with_otp()

    def get_token(self):
        if not self.is_token_valid():
            if not self._authenticate_with_otp():
                return None
        return self.id_token

    def get_api_headers(self, account_number=None):
        token = self.get_token()
        if not token:
            return None
        headers = {
            "Host": self.WALLET_HOST,
            "User-Agent": "Mozilla/5.0",
            "Content-Type": "application/json; charset=utf-8",
            "x-api-key": TIGO_API_KEY,
            "Authorization": f"Bearer {token}"
        }
        if account_number:
            headers["accountnumber"] = account_number
        return headers

    def force_token_refresh(self):
        self.id_token = None
        self.token_expires_at = None
        return self._authenticate_with_otp()

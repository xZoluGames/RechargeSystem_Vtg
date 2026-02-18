#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tigo_auth_sms.py - Autenticación con Tigo Money usando SMS Forwarder
Versión optimizada con mejor manejo de OTP y sin dependencia de Gmail
"""

import requests
import json
import time
import logging
import uuid
import os
from datetime import datetime, timedelta
from typing import Optional, Dict
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from config import (
    TIGO_USER,
    TIGO_PASSWORD,
    TIGO_BASE_URL_LOGIN,
    TIGO_API_KEY,
    PROXY_CONFIG,
    REQUEST_TIMEOUT
)

logger = logging.getLogger(__name__)
http_logger = logging.getLogger('http_requests')

if not http_logger.handlers:
    http_handler = logging.FileHandler('logs/http_requests.log', encoding='utf-8')
    http_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
    http_logger.addHandler(http_handler)
    http_logger.setLevel(logging.INFO)


# ============================================================
# 📱 SMS OTP READER (Versión mejorada)
# ============================================================
class SMSOTPReader:
    """
    Lee códigos OTP desde archivo generado por SMS Forwarder
    Versión optimizada con mejor manejo de timeouts y reenvíos
    """
    
    def __init__(self, otp_file_path: str, resend_callback=None):
        """
        Args:
            otp_file_path: Ruta al archivo donde se guarda el OTP
            resend_callback: Función para reenviar OTP si no llega
        """
        self.otp_file = otp_file_path
        self.resend_callback = resend_callback
        self.max_wait_time = 300  # 5 minutos máximo
        self.check_interval = 2   # Verificar cada 2 segundos
        self.resend_interval = 60 # Reenviar cada 60 segundos
        
    def _read_otp_from_file(self) -> Optional[tuple]:
        """
        Lee el OTP del archivo
        
        Returns:
            Tupla (otp, timestamp) o None si no hay OTP válido
        """
        try:
            if not os.path.exists(self.otp_file):
                return None
                
            with open(self.otp_file, 'r', encoding='utf-8') as f:
                lines = f.read().strip().split('\n')
                
            if len(lines) >= 2:
                otp = lines[0].strip()
                timestamp = lines[1].strip()
                
                # Validar que el OTP sea de 6 dígitos
                if otp.isdigit() and len(otp) == 6:
                    return (otp, timestamp)
                else:
                    logger.warning(f"OTP inválido en archivo: {otp}")
                    
        except Exception as e:
            logger.error(f"Error leyendo archivo OTP: {e}")
            
        return None
    
    def _clear_otp_file(self):
        """Limpia el archivo OTP después de usarlo"""
        try:
            if os.path.exists(self.otp_file):
                os.remove(self.otp_file)
                logger.info("🗑️ Archivo OTP limpiado")
        except Exception as e:
            logger.error(f"Error limpiando archivo OTP: {e}")
    
    def _is_otp_recent(self, timestamp_str: str, max_age_seconds: int = 300) -> bool:
        """
        Verifica si el OTP es reciente
        
        Args:
            timestamp_str: Timestamp en formato ISO
            max_age_seconds: Edad máxima permitida en segundos (default: 5 min)
            
        Returns:
            True si el OTP es reciente
        """
        try:
            otp_time = datetime.fromisoformat(timestamp_str)
            age = (datetime.now() - otp_time).total_seconds()
            
            if age <= max_age_seconds:
                logger.info(f"✅ OTP es reciente ({int(age)}s de antigüedad)")
                return True
            else:
                logger.warning(f"⚠️ OTP es antiguo ({int(age)}s de antigüedad)")
                return False
        except Exception as e:
            logger.error(f"Error verificando antigüedad del OTP: {e}")
            return False
    
    def wait_for_otp(self) -> Optional[str]:
        """
        Espera y retorna un código OTP desde SMS
        
        Returns:
            Código OTP de 6 dígitos o None si falla
        """
        logger.info("=" * 80)
        logger.info("📱 ESPERANDO OTP DESDE SMS FORWARDER")
        logger.info(f"📂 Archivo monitoreado: {self.otp_file}")
        logger.info(f"⏱️  Timeout máximo: {self.max_wait_time}s")
        logger.info("=" * 80)
        
        start_time = time.time()
        last_resend = start_time
        checks_count = 0
        
        # Limpiar archivo OTP antiguo antes de empezar
        self._clear_otp_file()
        logger.info("🧹 Archivo OTP limpiado, listo para recibir nuevo código")
        
        while (time.time() - start_time) < self.max_wait_time:
            checks_count += 1
            elapsed = int(time.time() - start_time)
            
            # Verificar si hay OTP en el archivo
            otp_data = self._read_otp_from_file()
            
            if otp_data:
                otp, timestamp = otp_data
                
                logger.info(f"📥 OTP encontrado en archivo: {otp}")
                logger.info(f"🕐 Timestamp: {timestamp}")
                
                # Verificar que sea reciente (últimos 5 minutos)
                if self._is_otp_recent(timestamp, max_age_seconds=300):
                    logger.info(f"✅ OTP VÁLIDO RECIBIDO: {otp}")
                    logger.info(f"⏱️  Tiempo de espera: {elapsed}s")
                    
                    # Limpiar archivo después de leer
                    self._clear_otp_file()
                    
                    return otp
                else:
                    logger.warning(f"⚠️ OTP encontrado pero es demasiado antiguo")
                    self._clear_otp_file()
            
            # Mostrar progreso cada 10 segundos
            if elapsed > 0 and elapsed % 10 == 0 and checks_count % 5 == 0:
                logger.info(f"⏳ Esperando OTP... ({elapsed}s / {self.max_wait_time}s)")
            
            # Reenviar OTP si ha pasado el intervalo
            if (time.time() - last_resend) > self.resend_interval:
                logger.info("=" * 60)
                logger.info(f"🔄 Reenviando solicitud de OTP (pasaron {self.resend_interval}s)")
                logger.info("=" * 60)
                
                if self.resend_callback:
                    try:
                        success = self.resend_callback()
                        if success:
                            logger.info("✅ Solicitud de reenvío exitosa")
                        else:
                            logger.warning("⚠️ Solicitud de reenvío falló")
                        last_resend = time.time()
                    except Exception as e:
                        logger.error(f"❌ Error al reenviar OTP: {e}")
            
            # Esperar antes de verificar nuevamente
            time.sleep(self.check_interval)
        
        logger.error("=" * 80)
        logger.error(f"❌ TIMEOUT ESPERANDO OTP ({self.max_wait_time}s)")
        logger.error(f"Total de verificaciones: {checks_count}")
        logger.error("=" * 80)
        return None


# ============================================================
# 🟡 TIGO AUTH (Versión SMS - Sin Gmail)
# ============================================================
class TigoAuth:
    """
    Autenticación con Tigo Money usando OTP recibido por SMS
    Sin dependencia de Gmail - 100% basado en SMS Forwarder
    """
    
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

    def __init__(self, otp_file_path="/home/administrator/recargas_bot_tigo/ultimo_otp.txt"):
        self.id_token = None
        self.token_expires_at = None
        self.uuid = None

        self.base_url_login = TIGO_BASE_URL_LOGIN
        self.proxies = PROXY_CONFIG
        self.timeout = REQUEST_TIMEOUT

        self.session = requests.Session()
        self.session.proxies = self.proxies

        # SMS Reader - reemplaza completamente a Gmail
        self.sms_reader = SMSOTPReader(
            otp_file_path=otp_file_path,
            resend_callback=self._step2_request_otp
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
        """Log de requests HTTP"""
        http_logger.info(f"{'='*60}\n{method} {url}\n{headers}\n{json.dumps(payload, indent=2) if payload else ''}")

    def _log_response(self, status_code, headers, body):
        """Log de responses HTTP"""
        http_logger.info(f"RESPONSE {status_code}\n{headers}\n{body[:500]}\n{'='*60}")

    def _step1_validate_account(self) -> bool:
        """
        Paso 1: Validar cuenta y obtener UUID
        """
        try:
            logger.info("🔹 PASO 1: Validando cuenta")
            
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
                
                if self.uuid:
                    logger.info(f"✅ Cuenta validada - UUID: {self.uuid}")
                    return True
                else:
                    logger.error("❌ No se obtuvo UUID")
            else:
                logger.error(f"❌ Error validando cuenta: HTTP {r.status_code}")
                
        except Exception as e:
            logger.error(f"❌ Excepción en validación de cuenta: {e}")
        
        return False

    def _step2_request_otp(self) -> bool:
        """
        Paso 2: Solicitar envío de OTP por SMS
        """
        try:
            logger.info("🔹 PASO 2: Solicitando OTP")
            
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
            
            if r.status_code == 200:
                logger.info("✅ Solicitud de OTP enviada correctamente")
                logger.info("📱 Esperando SMS en el móvil...")
                return True
            else:
                logger.error(f"❌ Error solicitando OTP: HTTP {r.status_code}")
                
        except Exception as e:
            logger.error(f"❌ Excepción solicitando OTP: {e}")
        
        return False

    def _step3_validate_otp(self, otp: str) -> bool:
        """
        Paso 3: Validar el código OTP recibido
        """
        try:
            logger.info(f"🔹 PASO 3: Validando OTP {otp}")
            
            url = f"https://{self.WALLET_HOST}/utilities/v1-0-0-0/utils/otp?otp={otp}&phone={self.PHONE}&channel=phone"
            headers = self.base_headers.copy()
            headers["Host"] = self.WALLET_HOST
            headers["x-api-key"] = self.WALLET_API_KEY
            
            self._log_request("GET", url, headers)
            r = self.session.get(url, headers=headers, verify=False, timeout=self.timeout)
            self._log_response(r.status_code, r.headers, r.text)
            
            if r.status_code == 200:
                data = r.json()
                is_valid = data.get("validCode") is True
                
                if is_valid:
                    logger.info(f"✅ OTP {otp} validado correctamente")
                    return True
                else:
                    logger.error(f"❌ OTP {otp} es inválido")
            else:
                logger.error(f"❌ Error validando OTP: HTTP {r.status_code}")
                
        except Exception as e:
            logger.error(f"❌ Excepción validando OTP: {e}")
        
        return False

    def _step4_get_bearer_token(self) -> bool:
        """
        Paso 4: Obtener token Bearer de autenticación
        """
        try:
            logger.info("🔹 PASO 4: Obteniendo token Bearer")
            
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
                    
                    logger.info(f"✅ Token obtenido correctamente")
                    logger.info(f"⏰ Token expira en: {expires_in}s")
                    return True
                else:
                    logger.error("❌ No se recibió token en la respuesta")
            else:
                logger.error(f"❌ Error obteniendo token: HTTP {r.status_code}")
                
        except Exception as e:
            logger.error(f"❌ Excepción obteniendo token: {e}")
        
        return False

    def _authenticate_with_otp(self) -> bool:
        """
        Flujo completo de autenticación usando SMS
        """
        logger.info("=" * 80)
        logger.info("🚀 INICIANDO AUTENTICACIÓN CON TIGO MONEY (VÍA SMS)")
        logger.info("=" * 80)
        
        # Paso 1: Validar cuenta
        if not self._step1_validate_account():
            logger.error("❌ FALLÓ PASO 1: Validación de cuenta")
            return False
        
        # Paso 2: Solicitar OTP
        if not self._step2_request_otp():
            logger.error("❌ FALLÓ PASO 2: Solicitud de OTP")
            return False
        
        # Paso 3: Esperar OTP desde SMS
        logger.info("⏳ Esperando OTP desde SMS Forwarder...")
        otp = self.sms_reader.wait_for_otp()
        
        if not otp:
            logger.error("❌ FALLÓ PASO 3: No se recibió OTP")
            return False
        
        # Paso 4: Validar OTP
        if not self._step3_validate_otp(otp):
            logger.error(f"❌ FALLÓ PASO 4: OTP {otp} inválido")
            return False
        
        # Paso 5: Obtener token
        if not self._step4_get_bearer_token():
            logger.error("❌ FALLÓ PASO 5: Obtención de token")
            return False
        
        logger.info("=" * 80)
        logger.info("✅ AUTENTICACIÓN EXITOSA")
        logger.info("=" * 80)
        return True

    # ============================================================
    # MÉTODOS PÚBLICOS (Interfaz compatible con tigo_auth.py)
    # ============================================================
    
    def is_token_valid(self) -> bool:
        """Verifica si el token actual es válido"""
        is_valid = (
            self.id_token is not None and 
            self.token_expires_at is not None and 
            datetime.now() < self.token_expires_at
        )
        
        if is_valid:
            remaining = (self.token_expires_at - datetime.now()).total_seconds()
            logger.debug(f"Token válido - Expira en {int(remaining)}s")
        else:
            logger.debug("Token inválido o expirado")
        
        return is_valid

    def login(self) -> bool:
        """Inicia sesión y obtiene token"""
        return self._authenticate_with_otp()

    def get_token(self) -> Optional[str]:
        """Obtiene token válido (reautentica si es necesario)"""
        if not self.is_token_valid():
            logger.info("Token expirado, renovando...")
            if not self._authenticate_with_otp():
                return None
        
        return self.id_token

    def get_api_headers(self, account_number=None) -> Optional[Dict]:
        """Obtiene headers para hacer requests a la API"""
        token = self.get_token()
        
        if not token:
            logger.error("No se pudo obtener token para headers")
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

    def force_token_refresh(self) -> bool:
        """Fuerza actualización del token"""
        logger.info("Forzando renovación de token...")
        self.id_token = None
        self.token_expires_at = None
        return self._authenticate_with_otp()
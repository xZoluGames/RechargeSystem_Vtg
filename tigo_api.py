#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tigo_api.py - Integración con API de Tigo Money (MEJORADO)
"""

import requests
import json
import time
import random
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from config import PROXY_CONFIG, REQUEST_TIMEOUT, MAX_RETRY_ATTEMPTS
from config import (
    TIGO_BASE_URL_API, 
    MAX_ORDER_ATTEMPTS, 
    ORDER_CHECK_INTERVAL
)

logger = logging.getLogger(__name__)
http_logger = logging.getLogger('http_requests')
if not http_logger.handlers:
    http_handler = logging.FileHandler('logs/http_requests.log', encoding='utf-8')
    http_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
    http_logger.addHandler(http_handler)
    http_logger.setLevel(logging.INFO)

class TigoAPI:
    """Maneja las operaciones con la API de Tigo"""
    
    def __init__(self, auth_manager):
        self.auth = auth_manager
        self.last_order = None
        self.proxies = PROXY_CONFIG
        self.timeout = REQUEST_TIMEOUT
        # Session con reintentos
        self.session = requests.Session()
        self.session.proxies = self.proxies
        
        # NUEVO: Control de órdenes recientes para evitar duplicados
        self.recent_orders = {}  # {destination: {'timestamp': datetime, 'order_id': str}}
        self.order_cooldown_seconds = 65  # Esperar más de 60 segundos entre órdenes al mismo número
        
    def get_packages(self, destination_number: str) -> Tuple[bool, List[Dict], str]:
        """Obtiene los paquetes disponibles para un número"""
        try:
            headers = self.auth.get_api_headers(destination_number)
            if not headers:
                logger.warning("Headers inválidos, reintentando autenticación...")
                # Reintentar login
                if self.auth.login():
                    headers = self.auth.get_api_headers(destination_number)
                    if not headers:
                        return False, [], "Error de autenticación persistente"
                else:
                    return False, [], "Error de autenticación"
            
            logger.info(f"Consultando paquetes para: {destination_number}")
            
            response = self._make_request(
                'GET',
                f"{TIGO_BASE_URL_API}/middleware/api/v1.0.0/paquetes",
                headers=headers
            )
            
            if response.status_code == 403:
                logger.warning("Error 403, intentando renovar token...")
                # Forzar renovación de token
                self.auth.id_token = None
                if self.auth.login():
                    headers = self.auth.get_api_headers(destination_number)
                    response = self._make_request(
                        'GET',
                        f"{TIGO_BASE_URL_API}/middleware/api/v1.0.0/paquetes",
                        headers=headers
                    )
                else:
                    return False, [], "Error renovando autenticación"
            
            if response.status_code == 200:
                packages = response.json()
                logger.info(f"✅ {len(packages)} paquetes encontrados")
                return True, packages, "Paquetes obtenidos correctamente"
            else:
                logger.error(f"Error HTTP {response.status_code}: {response.text}")
                return False, [], f"Error obteniendo paquetes: código {response.status_code}"
                
        except Exception as e:
            logger.error(f"Error en get_packages: {str(e)}")
            return False, [], f"Error: {str(e)}"
    
    def can_create_order(self, destination: str) -> Tuple[bool, str]:
        """
        Verifica si se puede crear una orden para este destino
        Previene órdenes duplicadas dentro del período de cooldown
        """
        if destination in self.recent_orders:
            last_order = self.recent_orders[destination]
            time_elapsed = (datetime.now() - last_order['timestamp']).total_seconds()
            
            if time_elapsed < self.order_cooldown_seconds:
                remaining = int(self.order_cooldown_seconds - time_elapsed)
                logger.warning(f"Intento de orden muy pronto para {destination}. Esperar {remaining}s")
                return False, f"Por favor espera {remaining} segundos antes de hacer otra recarga al mismo número"
        
        return True, "OK"
    
    def generate_order_id(self) -> str:
        """Genera un ID único para la orden con timestamp para mayor unicidad"""
        timestamp_part = str(int(time.time() * 1000))[-6:]  # Últimos 6 dígitos del timestamp
        random_part = str(random.randint(100000000, 999999999))
        return timestamp_part + random_part
    
    def _make_request(self, method, url, **kwargs):
        """Helper para hacer requests con reintentos y logging"""
        for attempt in range(MAX_RETRY_ATTEMPTS):
            try:
                # Log más detallado
                http_logger.info(f"{'='*60}")
                http_logger.info(f"REQUEST [{attempt+1}/{MAX_RETRY_ATTEMPTS}]")
                http_logger.info(f"Method: {method}")
                http_logger.info(f"URL: {url}")
                
                if 'headers' in kwargs:
                    http_logger.info(f"Headers: {json.dumps(kwargs['headers'], indent=2)}")
                
                if 'json' in kwargs:
                    http_logger.info(f"Body: {json.dumps(kwargs['json'], indent=2)}")
                
                http_logger.info(f"Proxy: {self.proxies}")
                http_logger.info(f"Timeout: {self.timeout}s")
                
                kwargs['verify'] = False
                kwargs['timeout'] = self.timeout
                
                if method == 'GET':
                    response = self.session.get(url, **kwargs)
                else:
                    response = self.session.post(url, **kwargs)
                
                # Log de respuesta más detallado
                http_logger.info(f"RESPONSE Status: {response.status_code}")
                http_logger.info(f"Response Headers: {dict(response.headers)}")
                http_logger.info(f"Response Body: {response.text[:500]}")
                http_logger.info(f"{'='*60}")
                
                return response
                
            except requests.exceptions.ProxyError as e:
                http_logger.error(f"Proxy error en intento {attempt+1}: {str(e)}")
                if attempt == MAX_RETRY_ATTEMPTS - 1:
                    raise
                time.sleep(2)
            except requests.exceptions.Timeout:
                http_logger.warning(f"Timeout en intento {attempt+1} para {url}")
                if attempt == MAX_RETRY_ATTEMPTS - 1:
                    raise
                time.sleep(2)
            except Exception as e:
                http_logger.error(f"Error en intento {attempt+1}: {type(e).__name__}: {str(e)}")
                if attempt == MAX_RETRY_ATTEMPTS - 1:
                    raise
                time.sleep(2)
    
    def create_purchase_order(self, destination: str, package: Dict) -> Tuple[bool, Dict, str]:
        """
        Crea una orden de compra de paquete con prevención de duplicados
        
        Args:
            destination: Número de destino
            package: Diccionario con información del paquete
            
        Returns:
            Tupla (éxito, resultado, mensaje)
        """
        # NUEVO: Verificar si podemos crear la orden
        can_create, msg = self.can_create_order(destination)
        if not can_create:
            return False, {}, msg
        
        try:
            headers = self.auth.get_api_headers()
            if not headers:
                return False, {}, "Error de autenticación"
            
            headers["date"] = datetime.now().strftime("%d/%m/%Y")
            
            # Crear payload con ID único
            purchase_order_id = self.generate_order_id()
            
            payload = {
                "accountNumber": destination,
                "accountType": "subscribers",
                "applicationName": "tigomoney2-0-all-mobile-packets-tm-prd-py",
                "customerIpAddress": "181.00.000.00",
                "customerName": "Cliente TigoBOT",
                "deviceId": "0",
                "email": "tigobot@example.com",
                "paymentAmount": "1.0",
                "paymentChannel": "84",
                "paymentCurrencyCode": "PYG",
                "phoneNumber": destination,
                "productReference": package['id'],  # Usar el ID real del paquete
                "purchaseDetails": [
                    {
                        "name": package['id'],
                        "quantity": "1",
                        "amount": str(package['amount'])
                    }
                ],
                "purchaseOrderId": purchase_order_id,
                "updatePaymentSeparately": False,
                "billToAddress": {
                    "firstName": "Bot",
                    "lastName": "Tigo",
                    "country": "PY",
                    "city": "Asunción",
                    "street": "Calle Bot 123",
                    "postalCode": "1000",
                    "state": "Central",
                    "email": "tigobot@example.com"
                },
                "documentType": "nit",
                "documentNumber": "0",
                "deviceFingerprintId": "0",
                "createPaymentToken": False,
                "creditCardDetails": {
                    "accountNumber": "0982590181",  # Usuario fijo
                    "cvv": "0000"
                }
            }
            
            logger.info(f"💳 Creando orden para {destination} - Paquete: {package['name']} - ID: {purchase_order_id}")
            
            response = self._make_request(
                'POST',
                f"{TIGO_BASE_URL_API}/apigee/v1-0-0-0/paymentgateway/pg/customers/115b3a1d0ed4224d461c5bbf40093508/transactions/orders",
                headers=headers,
                json=payload
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get("httpStatusCode") == 200 and "body" in result:
                    order_data = result["body"]
                    self.last_order = order_data
                    
                    # NUEVO: Registrar la orden para prevenir duplicados
                    self.recent_orders[destination] = {
                        'timestamp': datetime.now(),
                        'order_id': order_data.get('orderId'),
                        'purchase_order_id': purchase_order_id
                    }
                    
                    logger.info(f"✅ Orden creada: {order_data.get('orderId')}")
                    return True, order_data, "Orden creada exitosamente"
                else:
                    error_msg = result.get('message', 'Error desconocido')
                    return False, {}, f"Error: {error_msg}"
            
            elif response.status_code == 409:
                # Error de duplicación
                logger.warning(f"Error 409: Orden duplicada detectada para {destination}")
                error_data = response.json()
                error_msg = "Debes esperar al menos 60 segundos antes de hacer otra recarga al mismo número"
                if 'errors' in error_data and len(error_data['errors']) > 0:
                    error_msg = error_data['errors'][0].get('userMessage', error_msg)
                return False, {}, error_msg
            
            else:
                logger.error(f"Error HTTP {response.status_code}")
                return False, {}, f"Error HTTP: {response.status_code}"
                
        except Exception as e:
            logger.error(f"Error en create_purchase_order: {str(e)}")
            return False, {}, f"Error al crear orden: {str(e)}"
    
    def check_order_status(self, order_id: str) -> Tuple[bool, Dict, str]:
        """
        Verifica el estado de una orden
        
        Args:
            order_id: ID de la orden
            
        Returns:
            Tupla (encontrada, datos, mensaje)
        """
        try:
            headers = self.auth.get_api_headers()
            if not headers:
                return False, {}, "Error de autenticación"
            
            headers["date"] = datetime.now().strftime("%d/%m/%Y")
            
            response = self._make_request(
                'GET',
                f"{TIGO_BASE_URL_API}/apigee/v1-0-0-0/paymentgateway/pg/customers/115b3a1d0ed4224d461c5bbf40093508/transactions/orders/{order_id}",
                headers=headers
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get("httpStatusCode") == 200 and "body" in result:
                    return True, result["body"], "Estado obtenido"
                else:
                    return False, {}, "Error en respuesta"
            else:
                return False, {}, f"Error HTTP: {response.status_code}"
                
        except Exception as e:
            logger.error(f"Error verificando orden: {str(e)}")
            return False, {}, str(e)
    
    def wait_for_completion(self, order_id: str, callback_func=None) -> Tuple[bool, Dict, str]:
        """
        Espera hasta que la orden se complete o falle definitivamente
        NO REINTENTA si la orden falla
        
        Args:
            order_id: ID de la orden
            callback_func: Función para actualizar estado (opcional)
            
        Returns:
            Tupla (éxito, datos_finales, mensaje)
        """
        logger.info(f"⏳ Esperando completación de orden {order_id}")
        
        start_time = time.time()
        timeout_seconds = 45  # Aumentar timeout a 45 segundos
        last_status = None
        
        for attempt in range(MAX_ORDER_ATTEMPTS):
            # Verificar timeout total
            if time.time() - start_time > timeout_seconds:
                logger.warning(f"Timeout total alcanzado para orden {order_id}")
                return False, {}, f"Tiempo de espera agotado ({timeout_seconds}s)"
            
            success, order_data, msg = self.check_order_status(order_id)
            
            if not success:
                # Si falla la verificación, esperar y reintentar
                time.sleep(2)
                continue
            
            status = order_data.get("status", "")
            payment_status = order_data.get("currentPaymentStatus", "")
            fulfillment_status = order_data.get("currentFulfillmentStatus", "")
            
            # Log solo si el estado cambió
            if status != last_status:
                logger.info(f"Estado orden {order_id}: {status} | Pago: {payment_status} | Fulfillment: {fulfillment_status}")
                last_status = status
            
            if callback_func:
                callback_func(attempt + 1, MAX_ORDER_ATTEMPTS, status)
            
            # IMPORTANTE: Detectar estados finales SIN REINTENTAR
            # ORDEN CRÍTICO: Verificar FALLOS antes que ÉXITOS para evitar falsos positivos
            
            # 1. ESTADOS DE FALLO - Verificar primero
            
            # Reembolso completado - FALLO DEFINITIVO
            if "Refund Completed" in status:
                logger.warning(f"⚠️ Orden {order_id} fue reembolsada completamente")
                return False, order_data, "La recarga fue cancelada y reembolsada."
            
            # Pago reembolsado - FALLO
            if payment_status == "Refunded":
                logger.warning(f"⚠️ Orden {order_id} - Pago reembolsado")
                return False, order_data, "La recarga falló y el pago fue reembolsado."
            
            # Fulfillment falló - FALLO DEFINITIVO
            if "Fulfillment Failed" in fulfillment_status:
                if "Refund" in status:
                    # Ya está en proceso de reembolso o reembolsado
                    logger.warning(f"⚠️ Orden {order_id} falló y está siendo reembolsada")
                    return False, order_data, "La recarga falló y será reembolsada. No se puede reintentar."
                else:
                    logger.warning(f"⚠️ Orden {order_id} falló en el procesamiento")
                    return False, order_data, "La recarga falló. Por favor intenta más tarde."
            
            # Pago rechazado - NO REINTENTAR
            if payment_status in ["Declined", "Failed", "Rejected"]:
                error_msg = order_data.get('pgErrorCode', 'Transacción rechazada')
                logger.error(f"❌ Pago rechazado para orden {order_id}: {error_msg}")
                return False, order_data, f"Pago rechazado: {error_msg}"
            
            # 2. ESTADOS DE ÉXITO - Verificar después de descartar todos los fallos
            if "Fulfillment Succeeded" in status or ("Completed" in status and "Refund" not in status):
                logger.info(f"✅ Recarga completada exitosamente - Orden {order_id}")
                return True, order_data, "Recarga exitosa"
            
            # Esperar antes del siguiente intento
            if attempt < MAX_ORDER_ATTEMPTS - 1:
                time.sleep(ORDER_CHECK_INTERVAL)
        
        # Si llegamos aquí, timeout sin estado definitivo
        logger.warning(f"Timeout esperando orden {order_id} - Último estado: {last_status}")
        return False, order_data if 'order_data' in locals() else {}, "Tiempo de espera agotado. Verifica el estado más tarde."
        """
        Espera hasta que la orden se complete o falle definitivamente
        NO REINTENTA si la orden falla
        
        Args:
            order_id: ID de la orden
            callback_func: Función para actualizar estado (opcional)
            
        Returns:
            Tupla (éxito, datos_finales, mensaje)
        """
        logger.info(f"⏳ Esperando completación de orden {order_id}")
        
        start_time = time.time()
        timeout_seconds = 45  # Aumentar timeout a 45 segundos
        last_status = None
        
        for attempt in range(MAX_ORDER_ATTEMPTS):
            # Verificar timeout total
            if time.time() - start_time > timeout_seconds:
                logger.warning(f"Timeout total alcanzado para orden {order_id}")
                return False, {}, f"Tiempo de espera agotado ({timeout_seconds}s)"
            
            success, order_data, msg = self.check_order_status(order_id)
            
            if not success:
                # Si falla la verificación, esperar y reintentar
                time.sleep(2)
                continue
            
            status = order_data.get("status", "")
            payment_status = order_data.get("currentPaymentStatus", "")
            fulfillment_status = order_data.get("currentFulfillmentStatus", "")
            
            # Log solo si el estado cambió
            if status != last_status:
                logger.info(f"Estado orden {order_id}: {status} | Pago: {payment_status} | Fulfillment: {fulfillment_status}")
                last_status = status
            
            if callback_func:
                callback_func(attempt + 1, MAX_ORDER_ATTEMPTS, status)
            
            # IMPORTANTE: Detectar estados finales SIN REINTENTAR
            
            # Estados de éxito
            if "Fulfillment Succeeded" in status or "Completed" in status:
                logger.info(f"✅ Recarga completada exitosamente - Orden {order_id}")
                return True, order_data, "Recarga exitosa"
            
            # Estados de fallo DEFINITIVOS - NO REINTENTAR
            if "Fulfillment Failed" in fulfillment_status:
                if "Refund" in status:
                    # Ya está en proceso de reembolso o reembolsado
                    logger.warning(f"⚠️ Orden {order_id} falló y está siendo reembolsada")
                    return False, order_data, "La recarga falló y será reembolsada. No se puede reintentar."
                else:
                    logger.warning(f"⚠️ Orden {order_id} falló en el procesamiento")
                    return False, order_data, "La recarga falló. Por favor intenta más tarde."
            
            # Pago rechazado - NO REINTENTAR
            if payment_status in ["Declined", "Failed", "Rejected"]:
                error_msg = order_data.get('pgErrorCode', 'Transacción rechazada')
                logger.error(f"❌ Pago rechazado para orden {order_id}: {error_msg}")
                return False, order_data, f"Pago rechazado: {error_msg}"
            
            # Si ya se completó el reembolso, es un fallo definitivo
            if "Refund Completed" in status:
                logger.warning(f"⚠️ Orden {order_id} fue reembolsada completamente")
                return False, order_data, "La recarga fue cancelada y reembolsada."
            
            # Esperar antes del siguiente intento
            if attempt < MAX_ORDER_ATTEMPTS - 1:
                time.sleep(ORDER_CHECK_INTERVAL)
        
        # Si llegamos aquí, timeout sin estado definitivo
        logger.warning(f"Timeout esperando orden {order_id} - Último estado: {last_status}")
        return False, order_data if 'order_data' in locals() else {}, "Tiempo de espera agotado. Verifica el estado más tarde."
    
    def process_recharge(self, destination: str, package: Dict, callback_func=None) -> Tuple[bool, Dict, str]:
        """
        Procesa una recarga completa SIN REINTENTOS AUTOMÁTICOS
        
        Args:
            destination: Número de destino
            package: Paquete a recargar
            callback_func: Función para actualizar estado
            
        Returns:
            Tupla (éxito, datos, mensaje)
        """
        logger.info(f"Iniciando proceso de recarga para {destination}")
        
        # Crear orden (con verificación de duplicados)
        success, order_data, msg = self.create_purchase_order(destination, package)
        
        if not success:
            logger.error(f"No se pudo crear la orden: {msg}")
            return False, {}, msg
        
        order_id = order_data.get('orderId')
        if not order_id:
            return False, {}, "No se recibió ID de orden"
        
        logger.info(f"Orden {order_id} creada, esperando completación...")
        
        # Esperar completación SIN REINTENTOS
        success, final_data, final_msg = self.wait_for_completion(order_id, callback_func)
        
        # Limpiar registro de orden reciente si falló
        if not success and destination in self.recent_orders:
            # Permitir reintentos manuales después de un fallo
            del self.recent_orders[destination]
        
        return success, final_data, final_msg
    
    def cleanup_old_orders(self):
        """Limpia órdenes antiguas del registro para liberar memoria"""
        current_time = datetime.now()
        to_remove = []
        
        for destination, order_info in self.recent_orders.items():
            time_elapsed = (current_time - order_info['timestamp']).total_seconds()
            if time_elapsed > 300:  # Limpiar después de 5 minutos
                to_remove.append(destination)
        
        for destination in to_remove:
            del self.recent_orders[destination]
            logger.debug(f"Limpiado registro de orden antigua para {destination}")
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sms_receiver.py - Receptor de SMS para OTP de Tigo Money
Recibe SMS desde SMS Forwarder y extrae códigos OTP
"""

from flask import Flask, request, jsonify
from datetime import datetime
import logging
import re
import os

app = Flask(__name__)

# Configuración de rutas
BASE_DIR = "/home/administrator/recargas_bot_tigo"
OTP_FILE = os.path.join(BASE_DIR, "ultimo_otp.txt")
LOG_FILE = os.path.join(BASE_DIR, "sms_log.txt")

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def extract_otp(text: str) -> str:
    """
    Extrae código OTP de 6 dígitos del mensaje de Tigo
    
    Patrones soportados:
    - "186976 es el codigo de verificacion..."
    - "Tu codigo es 186976"
    - "Codigo: 186976"
    - Cualquier número de 6 dígitos
    
    Args:
        text: Texto del SMS completo
        
    Returns:
        Código OTP de 6 dígitos o None
    """
    if not text:
        logger.warning("Texto del SMS vacío")
        return None
    
    logger.info(f"🔍 Buscando OTP en texto de {len(text)} caracteres")
    
    # Limpiar el texto (remover saltos de línea múltiples)
    text_clean = ' '.join(text.split())
    logger.debug(f"Texto limpio: {text_clean[:200]}")
    
    # PATRÓN 1: "XXXXXX es el codigo" (formato Tigo Money)
    pattern1 = r'(\d{6})\s+es\s+el\s+c[oó]digo'
    match = re.search(pattern1, text_clean, re.IGNORECASE)
    if match:
        otp = match.group(1)
        logger.info(f"✅ OTP encontrado con patrón 1: {otp}")
        return otp
    
    # PATRÓN 2: "codigo: XXXXXX" o "codigo XXXXXX"
    pattern2 = r'c[oó]digo[:\s]+(\d{6})'
    match = re.search(pattern2, text_clean, re.IGNORECASE)
    if match:
        otp = match.group(1)
        logger.info(f"✅ OTP encontrado con patrón 2: {otp}")
        return otp
    
    # PATRÓN 3: "tu codigo es XXXXXX"
    pattern3 = r'tu\s+c[oó]digo\s+es\s+(\d{6})'
    match = re.search(pattern3, text_clean, re.IGNORECASE)
    if match:
        otp = match.group(1)
        logger.info(f"✅ OTP encontrado con patrón 3: {otp}")
        return otp
    
    # PATRÓN 4: Cualquier secuencia de exactamente 6 dígitos
    # (excluye números de teléfono que suelen tener más dígitos)
    pattern4 = r'(?<!\d)(\d{6})(?!\d)'
    matches = re.findall(pattern4, text_clean)
    
    if matches:
        # Si hay múltiples coincidencias, tomar la primera
        otp = matches[0]
        logger.info(f"✅ OTP encontrado con patrón 4 (6 dígitos): {otp}")
        logger.debug(f"Total coincidencias encontradas: {len(matches)}")
        return otp
    
    logger.warning("⚠️ No se pudo extraer OTP con ningún patrón")
    logger.debug(f"Texto analizado: {text_clean}")
    return None


@app.route('/otp', methods=['POST', 'GET'])
def receive_otp():
    """
    Endpoint para recibir SMS con OTP
    
    Acepta:
    - POST con JSON: {"from": "numero", "content": "mensaje"}
    - POST con form-data
    - GET con query params: ?from=numero&content=mensaje
    """
    try:
        timestamp = datetime.now().isoformat()
        
        # Obtener datos según el método
        if request.method == 'POST':
            if request.is_json:
                data = request.json
            else:
                data = request.form.to_dict()
        else:
            data = request.args.to_dict()
        
        # Extraer información del SMS
        from_number = data.get('from', data.get('sender', 'unknown'))
        message = data.get('content', data.get('message', data.get('text', '')))
        
        logger.info("=" * 60)
        logger.info(f"📱 SMS recibido de: {from_number}")
        logger.info(f"📄 Contenido completo:")
        logger.info(f"{message}")
        logger.info("=" * 60)
        
        # Extraer OTP
        otp = extract_otp(message)
        
        if otp:
            logger.info(f"✅ OTP EXTRAÍDO EXITOSAMENTE: {otp}")
            
            # Guardar OTP con timestamp
            with open(OTP_FILE, 'w', encoding='utf-8') as f:
                f.write(f"{otp}\n{timestamp}")
            
            logger.info(f"💾 OTP guardado en: {OTP_FILE}")
            
            return jsonify({
                'status': 'success',
                'otp_extracted': True,
                'otp': otp,
                'timestamp': timestamp,
                'message': 'OTP extraído y guardado correctamente'
            }), 200
        else:
            logger.warning(f"⚠️ NO SE PUDO EXTRAER OTP")
            logger.warning(f"Mensaje recibido: {message[:200]}")
            
            return jsonify({
                'status': 'success',
                'otp_extracted': False,
                'message': 'SMS recibido pero sin OTP válido',
                'timestamp': timestamp
            }), 200
        
    except Exception as e:
        logger.error(f"🚨 ERROR procesando SMS: {str(e)}")
        logger.exception(e)
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/test', methods=['GET'])
def test():
    """Endpoint de prueba para verificar que el servidor está activo"""
    return jsonify({
        'status': 'ok',
        'message': 'Servidor SMS activo',
        'timestamp': datetime.now().isoformat(),
        'endpoints': {
            '/otp': 'POST/GET - Recibir SMS con OTP',
            '/test': 'GET - Verificar estado del servidor',
            '/last_otp': 'GET - Consultar último OTP recibido',
            '/health': 'GET - Health check'
        }
    }), 200


@app.route('/last_otp', methods=['GET'])
def get_last_otp():
    """
    Endpoint para consultar el último OTP recibido
    Útil para debugging
    """
    try:
        if os.path.exists(OTP_FILE):
            with open(OTP_FILE, 'r', encoding='utf-8') as f:
                lines = f.read().strip().split('\n')
                
            if len(lines) >= 2:
                otp = lines[0]
                timestamp = lines[1]
                
                # Calcular edad del OTP
                try:
                    otp_time = datetime.fromisoformat(timestamp)
                    age_seconds = (datetime.now() - otp_time).total_seconds()
                    
                    return jsonify({
                        'status': 'ok',
                        'otp': otp,
                        'received_at': timestamp,
                        'age_seconds': int(age_seconds),
                        'is_recent': age_seconds < 300  # Menos de 5 minutos
                    }), 200
                except:
                    return jsonify({
                        'status': 'ok',
                        'otp': otp,
                        'received_at': timestamp
                    }), 200
        
        return jsonify({
            'status': 'ok',
            'message': 'No hay OTP disponible'
        }), 200
        
    except Exception as e:
        logger.error(f"Error consultando último OTP: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'service': 'SMS OTP Receiver',
        'timestamp': datetime.now().isoformat()
    }), 200


@app.route('/clear_otp', methods=['POST'])
def clear_otp():
    """
    Endpoint para limpiar el OTP actual
    Útil para testing
    """
    try:
        if os.path.exists(OTP_FILE):
            os.remove(OTP_FILE)
            logger.info("🗑️ OTP limpiado manualmente")
            return jsonify({
                'status': 'success',
                'message': 'OTP limpiado correctamente'
            }), 200
        else:
            return jsonify({
                'status': 'success',
                'message': 'No había OTP para limpiar'
            }), 200
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


if __name__ == '__main__':
    logger.info("=" * 60)
    logger.info("🚀 Iniciando receptor SMS para Tigo OTP")
    logger.info(f"📂 Directorio base: {BASE_DIR}")
    logger.info(f"📝 Archivo OTP: {OTP_FILE}")
    logger.info(f"📋 Log: {LOG_FILE}")
    logger.info("=" * 60)
    
    app.run(host='0.0.0.0', port=5001, debug=False)
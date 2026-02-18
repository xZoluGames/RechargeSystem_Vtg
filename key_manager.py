#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
key_manager.py - Gestión de claves de acceso para Bot Tigo
"""

import json
import random
import string
import logging
from datetime import datetime, timedelta
from typing import Dict, Tuple, Optional
import os

from config import KEYS_FILE

logger = logging.getLogger(__name__)

class KeyManager:
    """Gestiona las claves de acceso del sistema"""
    
    def __init__(self):
        self.keys_file = KEYS_FILE
        self._ensure_file_exists()
    
    def _ensure_file_exists(self):
        """Crea el archivo de claves si no existe"""
        if not os.path.exists(self.keys_file):
            with open(self.keys_file, 'w', encoding='utf-8') as f:
                json.dump({}, f)
            logger.info(f"Archivo de claves creado: {self.keys_file}")
    
    def load_keys(self) -> Dict:
        """Carga todas las claves desde el archivo"""
        try:
            with open(self.keys_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except FileNotFoundError:
            logger.warning("Archivo de claves no encontrado, creando nuevo")
            self._ensure_file_exists()
            return {}
        except json.JSONDecodeError as e:
            logger.error(f"Error decodificando archivo de claves: {e}")
            return {}
    
    def save_keys(self, keys: Dict) -> bool:
        """Guarda las claves en el archivo"""
        try:
            with open(self.keys_file, 'w', encoding='utf-8') as f:
                json.dump(keys, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            logger.error(f"Error guardando claves: {e}")
            return False
    
    def generate_key(self, max_amount: int, valid_days: int) -> Optional[str]:
        """
        Genera una nueva clave única
        
        Args:
            max_amount: Monto máximo que puede usar la clave
            valid_days: Días de validez de la clave
            
        Returns:
            La clave generada o None si hay error
        """
        try:
            # Generar clave aleatoria
            key = ''.join(random.choices(string.ascii_uppercase + string.digits, k=12))
            keys = self.load_keys()
            
            # Asegurar que sea única
            while key in keys:
                key = ''.join(random.choices(string.ascii_uppercase + string.digits, k=12))
            
            # Crear datos de la clave
            keys[key] = {
                'created': datetime.now().isoformat(),
                'expires': (datetime.now() + timedelta(days=valid_days)).isoformat(),
                'max_amount': max_amount,
                'used_amount': 0,
                'used_by': None,
                'active': True,
                'created_by': 'admin',
                'use_count': 0
            }
            
            # Guardar
            if self.save_keys(keys):
                logger.info(f"Clave generada: {key} - Monto: {max_amount} - Días: {valid_days}")
                return key
            return None
            
        except Exception as e:
            logger.error(f"Error generando clave: {e}")
            return None
    
    def validate_key(self, key: str, user_id: int) -> Tuple[bool, str]:
        """
        Valida si una clave es válida para un usuario
        
        Args:
            key: Clave a validar
            user_id: ID del usuario
            
        Returns:
            Tupla (es_válida, mensaje)
        """
        keys = self.load_keys()
        
        # Verificar si existe
        if key not in keys:
            return False, "Clave inválida"
        
        key_data = keys[key]
        
        # Verificar si está activa
        if not key_data.get('active', True):
            return False, "Clave desactivada"
        
        # Verificar expiración
        try:
            expires = datetime.fromisoformat(key_data['expires'])
            if datetime.now() > expires:
                return False, "Clave expirada"
        except:
            return False, "Error en fecha de expiración"
        
        # Verificar si ya fue usada por otro usuario
        if key_data.get('used_by') and str(key_data['used_by']) != str(user_id):
            return False, "Clave ya utilizada por otro usuario"
        
        # Verificar saldo disponible
        remaining = key_data['max_amount'] - key_data.get('used_amount', 0)
        if remaining <= 0:
            return False, "Clave sin saldo disponible"
        
        return True, f"Clave válida. Saldo disponible: Gs. {remaining:,}"
    
    def use_amount(self, key: str, amount: int, user_id: int) -> bool:
        """
        Registra el uso de un monto de la clave
        
        Args:
            key: Clave a actualizar
            amount: Monto usado
            user_id: ID del usuario
            
        Returns:
            True si se actualizó correctamente
        """
        try:
            keys = self.load_keys()
            
            if key not in keys:
                logger.error(f"Clave {key} no encontrada")
                return False
            
            # Actualizar datos
            keys[key]['used_amount'] = keys[key].get('used_amount', 0) + amount
            keys[key]['used_by'] = user_id
            keys[key]['last_used'] = datetime.now().isoformat()
            
            # Incrementar contador de usos
            keys[key]['use_count'] = keys[key].get('use_count', 0) + 1
            
            # Guardar
            if self.save_keys(keys):
                logger.info(f"Clave {key} actualizada: +Gs. {amount:,}")
                return True
            return False
            
        except Exception as e:
            logger.error(f"Error actualizando uso de clave: {e}")
            return False
    
    def get_key_info(self, key: str) -> Optional[Dict]:
        """Obtiene información de una clave específica"""
        keys = self.load_keys()
        return keys.get(key)
    
    def get_remaining_balance(self, key: str) -> int:
        """Obtiene el saldo restante de una clave"""
        key_info = self.get_key_info(key)
        if key_info:
            return key_info['max_amount'] - key_info.get('used_amount', 0)
        return 0
    
    def get_active_keys(self) -> Dict:
        """Obtiene todas las claves activas"""
        keys = self.load_keys()
        active = {}
        
        for key, data in keys.items():
            if data.get('active', True):
                try:
                    expires = datetime.fromisoformat(data['expires'])
                    if datetime.now() <= expires:
                        active[key] = data
                except:
                    pass
        
        return active
    
    def deactivate_key(self, key: str) -> bool:
        """Desactiva una clave"""
        try:
            keys = self.load_keys()
            if key in keys:
                keys[key]['active'] = False
                keys[key]['deactivated_at'] = datetime.now().isoformat()
                return self.save_keys(keys)
            return False
        except Exception as e:
            logger.error(f"Error desactivando clave: {e}")
            return False
    
    def get_stats(self) -> Dict:
        """Obtiene estadísticas de las claves"""
        keys = self.load_keys()
        active_keys = self.get_active_keys()
        
        total_generated = sum(k['max_amount'] for k in keys.values())
        total_used = sum(k.get('used_amount', 0) for k in keys.values())
        
        return {
            'total_keys': len(keys),
            'active_keys': len(active_keys),
            'total_generated': total_generated,
            'total_used': total_used,
            'total_remaining': total_generated - total_used
        }
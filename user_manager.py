#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
user_manager.py - Gestión de usuarios del bot Tigo
"""

import json
import logging
from datetime import datetime
from typing import Dict, Optional, List
import os

from config import USERS_FILE, ADMIN_ID

logger = logging.getLogger(__name__)

class UserManager:
    """Gestiona los usuarios del sistema"""
    
    def __init__(self):
        self.users_file = USERS_FILE
        self._ensure_file_exists()
    
    def _ensure_file_exists(self):
        """Crea el archivo de usuarios si no existe"""
        if not os.path.exists(self.users_file):
            with open(self.users_file, 'w', encoding='utf-8') as f:
                json.dump({}, f)
            logger.info(f"Archivo de usuarios creado: {self.users_file}")
    
    def load_users(self) -> Dict:
        """Carga todos los usuarios desde el archivo"""
        try:
            with open(self.users_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except FileNotFoundError:
            logger.warning("Archivo de usuarios no encontrado, creando nuevo")
            self._ensure_file_exists()
            return {}
        except json.JSONDecodeError as e:
            logger.error(f"Error decodificando archivo de usuarios: {e}")
            return {}
    
    def save_users(self, users: Dict) -> bool:
        """Guarda los usuarios en el archivo"""
        try:
            with open(self.users_file, 'w', encoding='utf-8') as f:
                json.dump(users, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            logger.error(f"Error guardando usuarios: {e}")
            return False
    
    def register_user(self, user_id: int, username: str, first_name: str) -> bool:
        """
        Registra un nuevo usuario o actualiza su último acceso
        
        Args:
            user_id: ID de Telegram del usuario
            username: Username de Telegram
            first_name: Nombre del usuario
            
        Returns:
            True si se registró/actualizó correctamente
        """
        try:
            users = self.load_users()
            user_id_str = str(user_id)
            
            if user_id_str not in users:
                # Nuevo usuario
                users[user_id_str] = {
                    'id': user_id,
                    'username': username,
                    'first_name': first_name,
                    'registered': datetime.now().isoformat(),
                    'last_access': datetime.now().isoformat(),
                    'total_recharges': 0,
                    'successful_recharges': 0,
                    'failed_recharges': 0,
                    'total_amount': 0,
                    'active_key': None,
                    'is_admin': user_id == ADMIN_ID,
                    'is_blocked': False
                }
                logger.info(f"Nuevo usuario registrado: {user_id} - @{username}")
            else:
                # Usuario existente - actualizar último acceso
                users[user_id_str]['last_access'] = datetime.now().isoformat()
                users[user_id_str]['username'] = username  # Actualizar por si cambió
                users[user_id_str]['first_name'] = first_name
            
            return self.save_users(users)
            
        except Exception as e:
            logger.error(f"Error registrando usuario: {e}")
            return False
    
    def get_user(self, user_id: int) -> Optional[Dict]:
        """Obtiene información de un usuario específico"""
        users = self.load_users()
        return users.get(str(user_id))
    
    def set_active_key(self, user_id: int, key: str) -> bool:
        """
        Asigna una clave activa a un usuario
        
        Args:
            user_id: ID del usuario
            key: Clave a asignar
            
        Returns:
            True si se asignó correctamente
        """
        try:
            users = self.load_users()
            user_id_str = str(user_id)
            
            if user_id_str in users:
                users[user_id_str]['active_key'] = key
                users[user_id_str]['key_activated_at'] = datetime.now().isoformat()
                return self.save_users(users)
            
            logger.warning(f"Usuario {user_id} no encontrado")
            return False
            
        except Exception as e:
            logger.error(f"Error asignando clave: {e}")
            return False
    
    def get_active_key(self, user_id: int) -> Optional[str]:
        """Obtiene la clave activa de un usuario"""
        user = self.get_user(user_id)
        if user:
            return user.get('active_key')
        return None
    
    def update_stats(self, user_id: int, success: bool, amount: int = 0) -> bool:
        """
        Actualiza las estadísticas de recarga de un usuario
        
        Args:
            user_id: ID del usuario
            success: Si la recarga fue exitosa
            amount: Monto de la recarga
            
        Returns:
            True si se actualizó correctamente
        """
        try:
            users = self.load_users()
            user_id_str = str(user_id)
            
            if user_id_str not in users:
                logger.warning(f"Usuario {user_id} no encontrado para actualizar stats")
                return False
            
            user = users[user_id_str]
            user['total_recharges'] = user.get('total_recharges', 0) + 1
            
            if success:
                user['successful_recharges'] = user.get('successful_recharges', 0) + 1
                user['total_amount'] = user.get('total_amount', 0) + amount
                user['last_successful_recharge'] = datetime.now().isoformat()
            else:
                user['failed_recharges'] = user.get('failed_recharges', 0) + 1
                user['last_failed_recharge'] = datetime.now().isoformat()
            
            return self.save_users(users)
            
        except Exception as e:
            logger.error(f"Error actualizando estadísticas: {e}")
            return False
    
    def is_admin(self, user_id: int) -> bool:
        """Verifica si un usuario es administrador"""
        return user_id == ADMIN_ID
    
    def is_blocked(self, user_id: int) -> bool:
        """Verifica si un usuario está bloqueado"""
        user = self.get_user(user_id)
        if user:
            return user.get('is_blocked', False)
        return False
    
    def block_user(self, user_id: int, reason: str = "") -> bool:
        """Bloquea un usuario"""
        try:
            users = self.load_users()
            user_id_str = str(user_id)
            
            if user_id_str in users:
                users[user_id_str]['is_blocked'] = True
                users[user_id_str]['blocked_at'] = datetime.now().isoformat()
                users[user_id_str]['block_reason'] = reason
                logger.info(f"Usuario {user_id} bloqueado: {reason}")
                return self.save_users(users)
            
            return False
            
        except Exception as e:
            logger.error(f"Error bloqueando usuario: {e}")
            return False
    
    def unblock_user(self, user_id: int) -> bool:
        """Desbloquea un usuario"""
        try:
            users = self.load_users()
            user_id_str = str(user_id)
            
            if user_id_str in users:
                users[user_id_str]['is_blocked'] = False
                users[user_id_str]['unblocked_at'] = datetime.now().isoformat()
                logger.info(f"Usuario {user_id} desbloqueado")
                return self.save_users(users)
            
            return False
            
        except Exception as e:
            logger.error(f"Error desbloqueando usuario: {e}")
            return False
    
    def get_all_users(self) -> List[Dict]:
        """Obtiene lista de todos los usuarios"""
        users = self.load_users()
        return list(users.values())
    
    def get_active_users(self) -> List[Dict]:
        """Obtiene usuarios con clave activa"""
        users = self.load_users()
        active = []
        
        for user_data in users.values():
            if user_data.get('active_key') and not user_data.get('is_blocked', False):
                active.append(user_data)
        
        return active
    
    def get_stats(self) -> Dict:
        """Obtiene estadísticas generales de usuarios"""
        users = self.load_users()
        active_users = self.get_active_users()
        
        total_amount = sum(u.get('total_amount', 0) for u in users.values())
        total_recharges = sum(u.get('successful_recharges', 0) for u in users.values())
        
        return {
            'total_users': len(users),
            'active_users': len(active_users),
            'blocked_users': sum(1 for u in users.values() if u.get('is_blocked', False)),
            'total_recharges': total_recharges,
            'total_amount': total_amount
        }
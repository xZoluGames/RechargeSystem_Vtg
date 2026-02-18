#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
telegram_bot_tigo.py - Bot de Telegram para Sistema de Recargas Tigo
"""
import sys
import subprocess
import logging
import asyncio
import traceback
from typing import Optional, Dict, Any, List
from datetime import datetime
import json
import os
import time
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
from telegram.ext import (
    Application, 
    CommandHandler, 
    MessageHandler, 
    filters, 
    ContextTypes, 
    CallbackQueryHandler, 
    ConversationHandler
)

# Importar módulos del sistema
from config import (
    BOT_TOKEN, ADMIN_ID, MESSAGES,
    WAITING_DESTINATION, WAITING_CATEGORY, WAITING_PACKAGE, WAITING_CONFIRM,
    ADMIN_KEY_AMOUNT, ADMIN_KEY_DAYS,
    LOG_FORMAT, HISTORY_FILE
)
from tigo_auth_sms import TigoAuth
from tigo_api import TigoAPI
from key_manager import KeyManager
from user_manager import UserManager
from package_manager import PackageManager

# Configuración de logging
logging.basicConfig(
    format=LOG_FORMAT,
    level=logging.INFO,
    handlers=[
        logging.FileHandler('logs/bot.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)


class TelegramTigoBot:
    """Bot de Telegram para Sistema de Recargas Tigo"""
    
    def __init__(self):
        """Inicializa el bot con todos los componentes necesarios"""
        logger.info("=" * 60)
        logger.info("INICIANDO BOT DE RECARGAS TIGO")
        logger.info(f"Hora: {datetime.now()}")
        logger.info("=" * 60)
        
        # Componentes del sistema
        self.auth = TigoAuth()
        self.key_manager = KeyManager()
        self.user_manager = UserManager()
        self.package_manager = PackageManager()
        
        # API de Tigo (requiere autenticación)
        self.tigo_api: Optional[TigoAPI] = None
        
        # Sesiones de usuario para el proceso de recarga
        self.user_sessions: Dict[int, Dict[str, Any]] = {}
        
        # Sesiones de admin para generar claves
        self.admin_sessions: Dict[int, Dict[str, Any]] = {}
        
        logger.info("✓ Componentes base inicializados")
    
    async def initialize_auth(self) -> bool:
        """
        Inicializa la autenticación con Tigo
        
        Returns:
            True si la autenticación fue exitosa
        """
        logger.info("Autenticando con el sistema Tigo...")
        
        if not self.auth.login():
            logger.error("✗ Error en autenticación Tigo")
            return False
        
        # Inicializar API
        self.tigo_api = TigoAPI(self.auth)
        
        logger.info("✓ Sistema Tigo inicializado correctamente")
        return True
    
    async def ensure_auth(self) -> bool:
        """
        Verifica y renueva la autenticación si es necesario
        
        Returns:
            True si la autenticación es válida
        """
        if not self.auth.is_token_valid():
            logger.info("Token expirado, renovando...")
            return await self.initialize_auth()
        return True
    
    async def setup_bot_commands(self, application: Application) -> None:
        """Configura los comandos del bot para que aparezcan en el menú"""
        commands = [
            BotCommand("start", "🚀 Iniciar bot"),
            BotCommand("recarga", "💰 Nueva recarga"),
            BotCommand("misaldo", "💳 Ver mi saldo"),
            BotCommand("historial", "📜 Mi historial"),
            BotCommand("activar", "🔑 Activar clave"),
            BotCommand("ayuda", "❓ Ver ayuda"),
            BotCommand("cancelar", "❌ Cancelar operación"),
            BotCommand("restart", "🔄 Reiniciar bot"),
        ]
        
        admin_commands = commands + [
            BotCommand("generar_clave", "🔑 Generar clave"),
            BotCommand("ver_usuarios", "👥 Ver usuarios"),
            BotCommand("ver_claves", "🔑 Ver claves"),
            BotCommand("stats", "📊 Estadísticas"),
            BotCommand("historial_usuario", "📋 Historial de usuario"),
            BotCommand("actualizar_paquetes", "📦 Probar paquetes"),
            BotCommand("restart", "🔄 Reiniciar bot"),  # NUEVO
        ]
        
        await application.bot.set_my_commands(commands)
        
        # Configurar comandos especiales para admin
        await application.bot.set_my_commands(
            admin_commands,
            scope={'type': 'chat', 'chat_id': ADMIN_ID}
        )
        
        logger.info("✓ Comandos del bot configurados")
    
    # ============ COMANDOS BÁSICOS ============
    
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /start - Mensaje de bienvenida"""
        user = update.effective_user
        logger.info(f"Comando /start de {user.id} - @{user.username}")
        
        # Registrar usuario
        self.user_manager.register_user(user.id, user.username, user.first_name)
        
        # Verificar si está bloqueado
        if self.user_manager.is_blocked(user.id):
            await update.message.reply_text(
                "⚠️ Tu acceso está bloqueado.\nContacta al administrador."
            )
            return
        
        # Mensaje según tipo de usuario
        if self.user_manager.is_admin(user.id):
            keyboard = [
                [
                    InlineKeyboardButton("🔐 Generar Clave", callback_data='admin_genkey'),
                    InlineKeyboardButton("📊 Estadísticas", callback_data='admin_stats')
                ],
                [
                    InlineKeyboardButton("👥 Ver Usuarios", callback_data='admin_users'),
                    InlineKeyboardButton("📦 Test Paquetes", callback_data='admin_test_packages')
                ]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await update.message.reply_text(
                MESSAGES['welcome_admin'].format(name=user.first_name),
                parse_mode='Markdown',
                reply_markup=reply_markup
            )
        else:
            active_key = self.user_manager.get_active_key(user.id)
            
            if active_key:
                key_info = self.key_manager.get_key_info(active_key)
                if key_info:
                    balance = self.key_manager.get_remaining_balance(active_key)
                    
                    keyboard = [[
                        InlineKeyboardButton("💰 Nueva Recarga", callback_data='user_recharge'),
                        InlineKeyboardButton("💳 Mi Saldo", callback_data='user_balance')
                    ]]
                    reply_markup = InlineKeyboardMarkup(keyboard)
                    
                    await update.message.reply_text(
                        MESSAGES['welcome_user'].format(
                            name=user.first_name,
                            key=active_key,
                            balance=balance
                        ),
                        parse_mode='Markdown',
                        reply_markup=reply_markup
                    )
                else:
                    # La clave ya no existe o expiró
                    self.user_manager.set_active_key(user.id, None)
                    await update.message.reply_text(
                        MESSAGES['welcome_no_key'].format(name=user.first_name),
                        parse_mode='Markdown'
                    )
            else:
                await update.message.reply_text(
                    MESSAGES['welcome_no_key'].format(name=user.first_name),
                    parse_mode='Markdown'
                )
    async def restart_bot(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /restart - Reinicia el servicio del bot"""
        user = update.effective_user
        
        
        logger.info(f"🔄 Reinicio de servicio solicitado por {user.id}")
        
        await update.message.reply_text(
            "🔄 *REINICIANDO SERVICIO*\n"
            "━━━━━━━━━━━━━━━━━\n\n"
            "Reiniciando recargas_bot_tigo.service...\n"
            "Espera 10 segundos y usa /start",
            parse_mode='Markdown'
        )
        
        try:
            # Ejecutar comando systemctl con sudo
            result = subprocess.run(
                ['sudo', 'systemctl', 'restart', 'recargas_bot_tigo.service'],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            if result.returncode == 0:
                logger.info("✅ Comando de reinicio ejecutado exitosamente")
            else:
                logger.error(f"Error ejecutando reinicio: {result.stderr}")
                await update.message.reply_text(f"⚠️ Aguarde 5-30s para probar el bot nuevamente...: {result.stderr[:100]}")
                
        except subprocess.TimeoutExpired:
            logger.error("Timeout ejecutando comando de reinicio")
        except Exception as e:
            logger.error(f"Error ejecutando reinicio: {e}")
            await update.message.reply_text(f"⚠️ Error al reiniciar: {str(e)[:100]}")
    async def ayuda(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /ayuda - Muestra ayuda"""
        help_text = """🆘 *AYUDA - SISTEMA DE RECARGAS TIGO*
━━━━━━━━━━━━━━━━━━━

📱 *Comandos Principales:*
- `/recarga` - Iniciar nueva recarga
- `/misaldo` - Ver saldo de tu clave
- `/historial` - Ver tus últimas recargas
- `/activar CLAVE` - Activar una clave

📝 *Cómo hacer una recarga:*
1. Usa el comando `/recarga`
2. Ingresa el número de destino (10 dígitos)
3. Selecciona la categoría del paquete
4. Elige el paquete específico
5. Confirma la operación

⚠️ *Importante:*
- Necesitas una clave activa con saldo
- El número debe tener 10 dígitos
- Los paquetes varían según el número

💡 *Ejemplo de número:*
- 0981234567

❓ *Soporte:*
Contacta al administrador si tienes problemas."""
        
        # Agregar comandos de admin si es admin
        if self.user_manager.is_admin(update.effective_user.id):
            help_text += "\n\n🔐 *COMANDOS DE ADMINISTRADOR:*\n"
            help_text += "• `/generar_clave` - Generar nueva clave\n"
            help_text += "• `/ver_usuarios` - Lista de usuarios\n"
            help_text += "• `/ver_claves` - Claves activas\n"
            help_text += "• `/stats` - Estadísticas del sistema\n"
            help_text += "• `/historial_usuario ID` - Ver historial de un usuario\n"
            help_text += "• `/actualizar_paquetes` - Probar consulta de paquetes"
        
        await update.message.reply_text(help_text, parse_mode='Markdown')
    
    # ============ COMANDOS DE CLAVE ============
    async def status_bot(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /status - Ver estado del servicio"""
        user = update.effective_user
        
        if not self.user_manager.is_admin(user.id):
            await update.message.reply_text("⌛ No autorizado")
            return
        
        try:
            result = subprocess.run(
                ['systemctl', 'status', 'recargas_bot_tigo.service', '--no-pager', '-n', '10'],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            # Extraer información relevante
            lines = result.stdout.split('\n')
            status_info = []
            
            for line in lines:
                if 'Active:' in line or 'Main PID:' in line or 'Memory:' in line:
                    status_info.append(line.strip())
                elif line.strip().startswith('├─') or line.strip().startswith('└─'):
                    # Últimas líneas del log
                    status_info.append(line.strip()[2:])
            
            msg = "📊 *ESTADO DEL SERVICIO*\n"
            msg += "━━━━━━━━━━━━━━━━━\n\n"
            msg += "```\n"
            msg += "\n".join(status_info[:15])  # Limitar líneas
            msg += "\n```"
            
            await update.message.reply_text(msg, parse_mode='Markdown')
            
        except Exception as e:
            await update.message.reply_text(f"⚠️ Error obteniendo estado: {str(e)[:100]}")
    async def activar(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /activar CLAVE - Activa una clave de acceso"""
        user = update.effective_user
        
        if len(context.args) == 0:
            await update.message.reply_text(
                "❌ Uso correcto: /activar CLAVE\n"
                "Ejemplo: `/activar ABC123XYZ456`",
                parse_mode='Markdown'
            )
            return
        
        key = context.args[0].upper()
        logger.info(f"Usuario {user.id} activando clave {key}")
        
        # Validar clave
        is_valid, msg = self.key_manager.validate_key(key, user.id)
        
        if not is_valid:
            await update.message.reply_text(f"❌ {msg}")
            return
        
        # Activar clave
        self.user_manager.set_active_key(user.id, key)
        
        # Actualizar información de la clave
        self.key_manager.use_amount(key, 0, user.id)  # Solo marca como usada sin consumir
        
        key_info = self.key_manager.get_key_info(key)
        balance = self.key_manager.get_remaining_balance(key)
        expires = datetime.fromisoformat(key_info['expires'])
        
        keyboard = [[
            InlineKeyboardButton("💰 Hacer Recarga", callback_data='user_recharge'),
            InlineKeyboardButton("💳 Ver Saldo", callback_data='user_balance')
        ]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "✅ *CLAVE ACTIVADA*\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
            f"🔑 Clave: `{key}`\n"
            f"💰 Saldo: Gs. {balance:,}\n"
            f"📅 Expira: {expires.strftime('%d/%m/%Y')}\n\n"
            "¡Ya puedes hacer recargas!",
            parse_mode='Markdown',
            reply_markup=reply_markup
        )
    
    async def misaldo(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /misaldo - Muestra el saldo de la clave activa"""
        user = update.effective_user
        active_key = self.user_manager.get_active_key(user.id)
        
        if not active_key:
            await update.message.reply_text(
                "❌ No tienes una clave activa.\n"
                "Usa /activar CLAVE"
            )
            return
        
        # Validar que la clave siga siendo válida
        is_valid, msg = self.key_manager.validate_key(active_key, user.id)
        
        if not is_valid:
            self.user_manager.set_active_key(user.id, None)
            await update.message.reply_text(f"❌ Tu clave ya no es válida: {msg}")
            return
        
        key_info = self.key_manager.get_key_info(active_key)
        balance = self.key_manager.get_remaining_balance(active_key)
        expires = datetime.fromisoformat(key_info['expires'])
        days_left = (expires - datetime.now()).days
        
        # Calcular porcentaje usado
        used_percent = (key_info.get('used_amount', 0) / key_info['max_amount']) * 100 if key_info['max_amount'] > 0 else 0
        
        # Crear barra de progreso visual
        progress_bar = self._create_progress_bar(used_percent)
        
        await update.message.reply_text(
            "💳 *TU SALDO*\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
            f"🔑 Clave: `{active_key}`\n"
            f"💰 Disponible: *Gs. {balance:,}*\n"
            f"💸 Usado: Gs. {key_info.get('used_amount', 0):,}\n"
            f"📊 Límite: Gs. {key_info['max_amount']:,}\n\n"
            f"Uso: {progress_bar} {used_percent:.1f}%\n\n"
            f"📅 Expira en: {days_left} días\n"
            f"📢 Recargas realizadas: {key_info.get('use_count', 0)}",
            parse_mode='Markdown'
        )
    
    async def historial(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /historial - Muestra historial del usuario"""
        user = update.effective_user
        
        # Cargar historial completo y filtrar por usuario
        history = self._load_user_history(user.id)
        
        if not history:
            await update.message.reply_text("📭 No tienes recargas en tu historial")
            return
        
        # Preparar mensaje con las últimas 10 recargas
        msg = "📜 *TU HISTORIAL DE RECARGAS*\n"
        msg += "━━━━━━━━━━━━━━━━━━━\n\n"
        
        for i, trans in enumerate(history[:10], 1):
            timestamp = datetime.fromisoformat(trans['timestamp'])
            status_icon = "✅" if trans['status'] == "SUCCESS" else "❌"
            
            msg += f"{i}. {status_icon} {timestamp.strftime('%d/%m %H:%M')}\n"
            msg += f"   📱 {trans['destination']}\n"
            msg += f"   📦 {trans.get('package_name', 'N/A')}\n"
            msg += f"   💰 Gs. {trans['amount']:,}\n"
            
            if trans['status'] == "FAILED":
                msg += f"   ⚠️ {trans.get('error', 'Error')[:30]}\n"
            
            msg += "\n"
        
        # Estadísticas
        total_success = sum(1 for t in history if t['status'] == "SUCCESS")
        total_amount = sum(t['amount'] for t in history if t['status'] == "SUCCESS")
        
        msg += "━━━━━━━━━━━━━━━━━━━\n"
        msg += f"📊 *Estadísticas:*\n"
        msg += f"• Total recargas: {len(history)}\n"
        msg += f"• Exitosas: {total_success}\n"
        msg += f"• Total recargado: Gs. {total_amount:,}"
        
        await update.message.reply_text(msg[:4000], parse_mode='Markdown')
    
    # ============ PROCESO DE RECARGA ============
    
    async def recarga(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Comando /recarga - Inicia proceso de recarga"""
        user = update.effective_user
        logger.info(f"Usuario {user.id} iniciando recarga")
        
        # Verificar bloqueo
        if self.user_manager.is_blocked(user.id):
            await update.message.reply_text("⚠️ Tu acceso está bloqueado.")
            return ConversationHandler.END
        
        # Verificar clave (excepto admin)
        if not self.user_manager.is_admin(user.id):
            active_key = self.user_manager.get_active_key(user.id)
            
            if not active_key:
                await update.message.reply_text(
                    "❌ No tienes una clave activa.\n"
                    "Usa /activar CLAVE"
                )
                return ConversationHandler.END
            
            # Validar clave
            is_valid, msg = self.key_manager.validate_key(active_key, user.id)
            
            if not is_valid:
                self.user_manager.set_active_key(user.id, None)
                await update.message.reply_text(f"❌ Tu clave ya no es válida: {msg}")
                return ConversationHandler.END
        
        # Verificar autenticación
        if not await self.ensure_auth():
            await update.message.reply_text("❌ Error de conexión. Intenta más tarde.")
            return ConversationHandler.END
        
        # Inicializar sesión
        self.user_sessions[user.id] = {
            'timestamp': datetime.now(),
            'user_id': user.id
        }
        
        await update.message.reply_text(
            MESSAGES['recharge_start'],
            parse_mode='Markdown'
        )
        
        return WAITING_DESTINATION
    
    async def receive_destination(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Recibe el número de destino y consulta paquetes"""
        user = update.effective_user
        text = update.message.text.strip()
        
        # Limpiar número (solo dígitos)
        import re
        clean_number = re.sub(r'\D', '', text)
        
        if len(clean_number) != 10:
            await update.message.reply_text(
                "❌ Número inválido.\n"
                "Debe tener 10 dígitos.\n"
                "Ejemplo: 0981234567\n\n"
                "Intenta nuevamente:"
            )
            return WAITING_DESTINATION
        
        self.user_sessions[user.id]['destination'] = clean_number
        
        # Mostrar mensaje de búsqueda
        search_msg = await update.message.reply_text(
            "🔍 Consultando paquetes disponibles...\n"
            "Por favor espera un momento..."
        )
        
        # Consultar paquetes
        success, packages, error_msg = self.tigo_api.get_packages(clean_number)
        
        if not success:
            await search_msg.edit_text(
                f"❌ Error consultando paquetes:\n{error_msg}\n\n"
                "Por favor intenta nuevamente."
            )
            return ConversationHandler.END
        
        if not packages:
            await search_msg.edit_text(
                "❌ No se encontraron paquetes disponibles para este número.\n"
                "Verifica que el número sea correcto."
            )
            return ConversationHandler.END
        
        # Organizar paquetes por categoría
        organized = self.package_manager.organize_packages(packages)
        self.user_sessions[user.id]['packages'] = packages
        self.user_sessions[user.id]['organized_packages'] = organized
        
        # Guardar en cache
        self.package_manager.store_packages_for_number(clean_number, packages)
        
        # Crear botones de categorías
        keyboard = []
        for category, packs in organized.items():
            keyboard.append([
                InlineKeyboardButton(
                    f"{category} ({len(packs)} paquetes)",
                    callback_data=f"cat_{category}"
                )
            ])
        
        keyboard.append([InlineKeyboardButton("❌ Cancelar", callback_data="cancel")])
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await search_msg.edit_text(
            f"📱 Destino: *{clean_number}*\n\n"
            f"{MESSAGES['select_category']}",
            parse_mode='Markdown',
            reply_markup=reply_markup
        )
        
        return WAITING_CATEGORY
    
    async def receive_category(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Recibe la categoría seleccionada y muestra paquetes"""
        query = update.callback_query
        await query.answer()
        
        user = query.from_user
        
        if query.data == "cancel":
            await query.edit_message_text("❌ Recarga cancelada")
            return ConversationHandler.END
        
        category = query.data.replace("cat_", "")
        self.user_sessions[user.id]['category'] = category
        
        # Obtener paquetes de la categoría
        organized = self.user_sessions[user.id]['organized_packages']
        packages = organized.get(category, [])
        
        # Crear botones de paquetes (máximo 20)
        keyboard = []
        for i, package in enumerate(packages[:20]):
            button_text = self.package_manager.format_package_name(package)
            keyboard.append([
                InlineKeyboardButton(
                    button_text,
                    callback_data=f"pack_{package['id']}"
                )
            ])
        
        # Botones de navegación
        nav_buttons = []
        nav_buttons.append(InlineKeyboardButton("⬅️ Atrás", callback_data="back_to_categories"))
        nav_buttons.append(InlineKeyboardButton("❌ Cancelar", callback_data="cancel"))
        keyboard.append(nav_buttons)
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(
            MESSAGES['select_package'].format(category=category),
            parse_mode='Markdown',
            reply_markup=reply_markup
        )
        
        return WAITING_PACKAGE
    
    async def receive_package(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Recibe el paquete seleccionado y pide confirmación"""
        query = update.callback_query
        await query.answer()
        
        user = query.from_user
        
        if query.data == "cancel":
            await query.edit_message_text("❌ Recarga cancelada")
            return ConversationHandler.END
        
        if query.data == "back_to_categories":
            # Volver a mostrar categorías
            organized = self.user_sessions[user.id]['organized_packages']
            keyboard = []
            for category, packs in organized.items():
                keyboard.append([
                    InlineKeyboardButton(
                        f"{category} ({len(packs)} paquetes)",
                        callback_data=f"cat_{category}"
                    )
                ])
            keyboard.append([InlineKeyboardButton("❌ Cancelar", callback_data="cancel")])
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            destination = self.user_sessions[user.id]['destination']
            await query.edit_message_text(
                f"📱 Destino: *{destination}*\n\n"
                f"{MESSAGES['select_category']}",
                parse_mode='Markdown',
                reply_markup=reply_markup
            )
            return WAITING_CATEGORY
        
        # Obtener paquete seleccionado
        package_id = query.data.replace("pack_", "")
        packages = self.user_sessions[user.id]['packages']
        
        selected_package = self.package_manager.search_package_by_id(packages, package_id)
        
        if not selected_package:
            await query.edit_message_text("❌ Error: Paquete no encontrado")
            return ConversationHandler.END
        
        self.user_sessions[user.id]['selected_package'] = selected_package
        
        # Verificar saldo de clave
        if not self.user_manager.is_admin(user.id):
            active_key = self.user_manager.get_active_key(user.id)
            balance = self.key_manager.get_remaining_balance(active_key)
            
            if selected_package['amount'] > balance:
                await query.edit_message_text(
                    f"❌ Saldo insuficiente\n"
                    f"Disponible: Gs. {balance:,}\n"
                    f"Requerido: Gs. {selected_package['amount']:,}"
                )
                return ConversationHandler.END
        
        # Mostrar confirmación
        destination = self.user_sessions[user.id]['destination']
        
        keyboard = [[
            InlineKeyboardButton("✅ Confirmar", callback_data='confirm_yes'),
            InlineKeyboardButton("❌ Cancelar", callback_data='confirm_no')
        ]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(
            MESSAGES['recharge_confirm'].format(
                destination=destination,
                package_name=selected_package['name'],
                amount=selected_package['amount'],
                description=selected_package.get('description', 'N/A'),
                validity=selected_package.get('validity', 'N/A')
            ),
            parse_mode='Markdown',
            reply_markup=reply_markup
        )
        
        return WAITING_CONFIRM
    async def ver_ordenes_fallidas(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """
        Comando /ver_ordenes_fallidas - Muestra las últimas órdenes que fallaron
        """
        user = update.effective_user
        
        if not self.user_manager.is_admin(user.id):
            await update.message.reply_text("❌ No autorizado")
            return
        
        from config import FAILED_ORDERS_FILE
        
        # Cargar órdenes fallidas
        if not os.path.exists(FAILED_ORDERS_FILE):
            await update.message.reply_text("📭 No hay registro de órdenes fallidas")
            return
        
        try:
            with open(FAILED_ORDERS_FILE, 'r', encoding='utf-8') as f:
                failed_orders = json.load(f)
        except:
            await update.message.reply_text("❌ Error al leer archivo de órdenes fallidas")
            return
        
        if not failed_orders:
            await update.message.reply_text("📭 No hay órdenes fallidas registradas")
            return
        
        msg = "🔴 *ÚLTIMAS ÓRDENES FALLIDAS*\n"
        msg += "━━━━━━━━━━━━━━━━━\n\n"
        
        # Estadísticas generales
        today = datetime.now().date()
        today_fails = 0
        
        for order in failed_orders[:10]:  # Mostrar últimas 10
            timestamp = datetime.fromisoformat(order['timestamp'])
            
            if timestamp.date() == today:
                today_fails += 1
            
            # Información del usuario
            user_info = self.user_manager.get_user(order['user_id'])
            user_name = user_info.get('first_name', 'Usuario') if user_info else 'Desconocido'
            
            msg += f"🕐 {timestamp.strftime('%d/%m %H:%M')}\n"
            msg += f"👤 {user_name} (ID: {order['user_id']})\n"
            msg += f"📱 Destino: {order['destination']}\n"
            msg += f"📦 Paquete: {order['package_name']}\n"
            msg += f"💰 Monto: Gs. {order['amount']:,}\n"
            
            if order.get('order_id'):
                msg += f"🆔 Orden: `{order['order_id']}`\n"
            
            # Tipo de error
            error = order.get('error', 'Error desconocido')
            if "reembolsa" in error.lower() or "refund" in error.lower():
                msg += "⚠️ Estado: Reembolsado\n"
            elif "duplica" in error.lower():
                msg += "🔄 Estado: Duplicado\n"
            elif "timeout" in error.lower():
                msg += "⏱️ Estado: Timeout\n"
            else:
                msg += f"❌ Error: {error[:50]}\n"
            
            msg += "\n"
        
        # Resumen
        msg += "━━━━━━━━━━━━━━━━━\n"
        msg += f"📊 *Resumen:*\n"
        msg += f"• Total registradas: {len(failed_orders)}\n"
        msg += f"• Fallos hoy: {today_fails}\n"
        
        # Análisis de errores comunes
        error_types = {}
        for order in failed_orders:
            error = order.get('error', '')
            if "reembolsa" in error.lower() or "refund" in error.lower():
                error_types['Reembolsos'] = error_types.get('Reembolsos', 0) + 1
            elif "duplica" in error.lower():
                error_types['Duplicados'] = error_types.get('Duplicados', 0) + 1
            elif "timeout" in error.lower():
                error_types['Timeouts'] = error_types.get('Timeouts', 0) + 1
            else:
                error_types['Otros'] = error_types.get('Otros', 0) + 1
        
        if error_types:
            msg += "\n📈 *Tipos de error:*\n"
            for error_type, count in error_types.items():
                percentage = (count / len(failed_orders)) * 100
                msg += f"• {error_type}: {count} ({percentage:.1f}%)\n"
        
        await update.message.reply_text(msg[:4000], parse_mode='Markdown')

    async def verificar_orden(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """
        Comando /verificar_orden ORDER_ID - Verifica el estado actual de una orden
        """
        user = update.effective_user
        
        if not self.user_manager.is_admin(user.id):
            await update.message.reply_text("❌ No autorizado")
            return
        
        if len(context.args) == 0:
            await update.message.reply_text(
                "❌ Uso: /verificar_orden ORDER_ID\n"
                "Ejemplo: `/verificar_orden 606019648`",
                parse_mode='Markdown'
            )
            return
        
        order_id = context.args[0]
        
        if not await self.ensure_auth():
            await update.message.reply_text("❌ Error de autenticación")
            return
        
        msg = await update.message.reply_text(f"🔍 Verificando orden {order_id}...")
        
        success, order_data, error = self.tigo_api.check_order_status(order_id)
        
        if not success:
            await msg.edit_text(f"❌ Error verificando orden: {error}")
            return
        
        # Formatear información de la orden
        text = f"📋 *INFORMACIÓN DE ORDEN {order_id}*\n"
        text += "━━━━━━━━━━━━━━━━━\n\n"
        
        text += f"📊 Estado: {order_data.get('status', 'N/A')}\n"
        text += f"💳 Pago: {order_data.get('currentPaymentStatus', 'N/A')}\n"
        text += f"📦 Fulfillment: {order_data.get('currentFulfillmentStatus', 'N/A')}\n"
        text += f"🔄 Transacción: {order_data.get('transactionId', 'N/A')}\n"
        text += f"📱 Teléfono: {order_data.get('phoneNumber', 'N/A')}\n"
        text += f"💰 Monto: Gs. {order_data.get('paymentAmount', 0):,}\n"
        
        # Detalles del paquete
        order_body = order_data.get('orderBody', [])
        if order_body:
            package = order_body[0]
            text += f"\n📦 *Paquete:*\n"
            text += f"• Nombre: {package.get('name', 'N/A')}\n"
            text += f"• Cantidad: {package.get('quantity', 'N/A')}\n"
            text += f"• Precio: Gs. {package.get('amount', 0):,}\n"
        
        # Estado final
        text += f"\n🎯 *Estados finales:*\n"
        text += f"• Pago final: {order_data.get('finalPaymentStatus', 'N/A')}\n"
        text += f"• Fulfillment final: {order_data.get('finalFulfillmentStatus', 'N/A')}\n"
        
        # Interpretación del estado
        text += "\n━━━━━━━━━━━━━━━━━\n"
        status = order_data.get('status', '')
        payment_status = order_data.get('currentPaymentStatus', '')
        fulfillment_status = order_data.get('currentFulfillmentStatus', '')
        
        if "Fulfillment Succeeded" in status or "Completed" in status:
            text += "✅ La recarga se completó exitosamente"
        elif "Refund Completed" in status:
            text += "⚠️ La recarga fue cancelada y reembolsada"
        elif "Fulfillment Failed" in fulfillment_status:
            text += "❌ La recarga falló en el procesamiento"
        elif payment_status in ["Declined", "Failed"]:
            text += "❌ El pago fue rechazado"
        elif status == "Open":
            text += "⏳ La orden está en proceso"
        else:
            text += "❓ Estado desconocido o en transición"
        
        await msg.edit_text(text, parse_mode='Markdown')
    async def confirm_recharge(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """
        Confirma y procesa la recarga SIN REINTENTOS AUTOMÁTICOS
        """
        query = update.callback_query
        await query.answer()
        
        user = query.from_user
        
        if query.data == 'confirm_no':
            await query.edit_message_text("❌ Recarga cancelada")
            # Limpiar sesión
            if user.id in self.user_sessions:
                del self.user_sessions[user.id]
            return ConversationHandler.END
        
        if query.data == 'confirm_yes':
            session = self.user_sessions.get(user.id)
            
            if not session:
                await query.edit_message_text("❌ Sesión expirada")
                return ConversationHandler.END
            
            destination = session['destination']
            package = session['selected_package']
            
            # Verificar si hay una recarga reciente al mismo número
            if hasattr(self.tigo_api, 'recent_orders'):
                if destination in self.tigo_api.recent_orders:
                    order_info = self.tigo_api.recent_orders[destination]
                    time_elapsed = (datetime.now() - order_info['timestamp']).total_seconds()
                    
                    if time_elapsed < 65:  # Cooldown de 65 segundos
                        remaining = int(65 - time_elapsed)
                        await query.edit_message_text(
                            f"⏱️ *ESPERA REQUERIDA*\n"
                            f"━━━━━━━━━━━━━━━━━\n\n"
                            f"Debes esperar {remaining} segundos antes de hacer otra recarga al mismo número.\n\n"
                            f"_Esto es una medida de seguridad para evitar duplicaciones._",
                            parse_mode='Markdown'
                        )
                        # Limpiar sesión
                        del self.user_sessions[user.id]
                        return ConversationHandler.END
            
            # Mensaje inicial
            process_msg = await query.edit_message_text(
                "⏳ *PROCESANDO RECARGA*\n"
                "━━━━━━━━━━━━━━━━━\n\n"
                "🔄 Iniciando transacción...\n"
                "Por favor NO cierres esta conversación.\n"
                "⚫⚫⚫⚫⚫",
                parse_mode='Markdown'
            )
            
            # Crear tarea en background
            task = asyncio.create_task(
                asyncio.to_thread(
                    self.tigo_api.process_recharge,
                    destination,
                    package,
                    None
                )
            )
            
            # Actualizar mensaje mientras espera
            dots = 0
            start_time = time.time()
            last_update_time = time.time()
            timeout_seconds = 50  # Timeout aumentado
            
            while not task.done():
                current_time = time.time()
                
                # Verificar timeout total
                if current_time - start_time > timeout_seconds:
                    task.cancel()
                    await process_msg.edit_text(
                        "⚠️ *VERIFICACIÓN PENDIENTE*\n"
                        "━━━━━━━━━━━━━━━━━\n\n"
                        "La operación está tomando más tiempo del esperado.\n"
                        "Por favor verifica el estado en unos minutos.\n\n"
                        "_Si el problema persiste, contacta al administrador._",
                        parse_mode='Markdown'
                    )
                    del self.user_sessions[user.id]
                    return ConversationHandler.END
                
                # Actualizar animación cada 2 segundos
                if current_time - last_update_time >= 2:
                    dots = (dots + 1) % 6
                    progress = "⚫" * dots + "⚪" * (5 - dots)
                    elapsed_time = int(current_time - start_time)
                    
                    try:
                        status_msg = "🔄 Procesando orden..."
                        if elapsed_time > 10:
                            status_msg = "📡 Verificando con operador..."
                        if elapsed_time > 20:
                            status_msg = "⏳ Finalizando transacción..."
                        
                        await process_msg.edit_text(
                            f"⏳ *PROCESANDO RECARGA*\n"
                            f"━━━━━━━━━━━━━━━━━\n\n"
                            f"{status_msg}\n"
                            f"{progress}\n\n"
                            f"⏱️ Tiempo: {elapsed_time}s",
                            parse_mode='Markdown'
                        )
                        last_update_time = current_time
                    except:
                        pass  # Ignorar errores de flood
                
                await asyncio.sleep(1)
            
            # Obtener resultado
            try:
                success, result_data, error_msg = await task
            except asyncio.CancelledError:
                await process_msg.edit_text(
                    "❌ Operación cancelada por timeout",
                    parse_mode='Markdown'
                )
                del self.user_sessions[user.id]
                return ConversationHandler.END
            except Exception as e:
                logger.error(f"Error en proceso de recarga: {e}")
                await process_msg.edit_text(
                    f"❌ *ERROR INESPERADO*\n"
                    f"━━━━━━━━━━━━━━━━━\n\n"
                    f"Error: {str(e)[:100]}\n\n"
                    f"_Por favor contacta al administrador._",
                    parse_mode='Markdown'
                )
                del self.user_sessions[user.id]
                return ConversationHandler.END
            
            if success:
                # Recarga exitosa
                await process_msg.edit_text(
                    MESSAGES['recharge_success'].format(
                        destination=destination,
                        package_name=package['name'],
                        amount=package['amount'],
                        order_id=result_data.get('orderId', 'N/A'),
                        transaction_id=result_data.get('transactionId', 'N/A')
                    ),
                    parse_mode='Markdown'
                )
                
                # Actualizar estadísticas
                self.user_manager.update_stats(user.id, True, package['amount'])
                
                # Actualizar uso de clave
                if not self.user_manager.is_admin(user.id):
                    active_key = self.user_manager.get_active_key(user.id)
                    self.key_manager.use_amount(active_key, package['amount'], user.id)
                
                # Guardar en historial
                self._save_to_history(
                    user.id, destination, package, True, result_data, None
                )
                
                logger.info(f"✅ Recarga exitosa: {destination} - {package['name']} - Gs. {package['amount']:,}")
                
            else:
                # Manejar diferentes tipos de error
                error_title = "❌ *RECARGA NO COMPLETADA*"
                error_icon = "❌"
                action_msg = ""
                
                # Analizar el tipo de error
                if "espera" in error_msg.lower() or "cooldown" in error_msg.lower():
                    error_title = "⏱️ *ESPERA REQUERIDA*"
                    error_icon = "⏱️"
                    action_msg = "\n\n_Por seguridad, espera el tiempo indicado antes de reintentar._"
                elif "reembolsa" in error_msg.lower() or "refund" in error_msg.lower():
                    error_title = "⚠️ *RECARGA CANCELADA*"
                    error_icon = "⚠️"
                    action_msg = "\n\n_La recarga fue cancelada por el operador. No se realizó ningún cargo._"
                elif "duplica" in error_msg.lower():
                    error_title = "🔄 *ORDEN DUPLICADA*"
                    error_icon = "🔄"
                    action_msg = "\n\n_Ya existe una orden reciente para este número. Espera unos minutos._"
                elif "timeout" in error_msg.lower():
                    error_title = "⏱️ *TIEMPO AGOTADO*"
                    error_icon = "⏱️"
                    action_msg = "\n\n_La operación tardó demasiado. Verifica el estado más tarde._"
                else:
                    action_msg = "\n\n_Si el problema persiste, contacta al administrador._"
                
                await process_msg.edit_text(
                    f"{error_title}\n"
                    f"━━━━━━━━━━━━━━━━━\n\n"
                    f"{error_icon} {error_msg}"
                    f"{action_msg}",
                    parse_mode='Markdown'
                )
                
                # Actualizar estadísticas de fallo
                self.user_manager.update_stats(user.id, False)
                
                # Guardar en historial con más detalles
                self._save_to_history(
                    user.id, destination, package, False, result_data, error_msg
                )
                
                # Guardar orden fallida para seguimiento
                self._save_failed_order(user.id, destination, package, result_data, error_msg)
                
                logger.warning(f"❌ Recarga fallida para {destination}: {error_msg}")
            
            # Limpiar sesión
            del self.user_sessions[user.id]
            
            # Limpiar órdenes antiguas del registro
            if hasattr(self.tigo_api, 'cleanup_old_orders'):
                self.tigo_api.cleanup_old_orders()
            
            return ConversationHandler.END

    def _save_failed_order(self, user_id: int, destination: str, package: Dict, 
                        result_data: Dict, error: str) -> None:
        """
        Guarda información de órdenes fallidas para seguimiento
        """
        try:
            from config import FAILED_ORDERS_FILE
            
            # Cargar archivo existente o crear nuevo
            if os.path.exists(FAILED_ORDERS_FILE):
                with open(FAILED_ORDERS_FILE, 'r', encoding='utf-8') as f:
                    failed_orders = json.load(f)
            else:
                failed_orders = []
            
            # Agregar nueva orden fallida
            failed_order = {
                "timestamp": datetime.now().isoformat(),
                "user_id": user_id,
                "destination": destination,
                "package_id": package.get('id'),
                "package_name": package.get('name'),
                "amount": package.get('amount'),
                "order_id": result_data.get('orderId', '') if result_data else '',
                "transaction_id": result_data.get('transactionId', '') if result_data else '',
                "error": error,
                "status": result_data.get('status', '') if result_data else '',
                "payment_status": result_data.get('currentPaymentStatus', '') if result_data else ''
            }
            
            failed_orders.insert(0, failed_order)
            
            # Limitar a últimas 1000 órdenes fallidas
            failed_orders = failed_orders[:1000]
            
            # Guardar
            with open(FAILED_ORDERS_FILE, 'w', encoding='utf-8') as f:
                json.dump(failed_orders, f, ensure_ascii=False, indent=2)
                
            logger.info(f"Orden fallida guardada para tracking: {failed_order.get('order_id', 'N/A')}")
            
        except Exception as e:
            logger.error(f"Error guardando orden fallida: {e}")
    
    # ============ COMANDOS ADMIN ============
    
    async def generar_clave(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /generar_clave - Genera una nueva clave"""
        user = update.effective_user
        
        if not self.user_manager.is_admin(user.id):
            await update.message.reply_text("❌ No autorizado")
            return
        
        if len(context.args) != 2:
            await update.message.reply_text(
                "❌ Uso: /generar_clave MONTO DIAS\n"
                "Ejemplo: `/generar_clave 100000 30`",
                parse_mode='Markdown'
            )
            return
        
        try:
            monto = int(context.args[0])
            dias = int(context.args[1])
            
            if monto < 1000:
                await update.message.reply_text("❌ El monto mínimo es 1,000")
                return
            
            if dias < 1 or dias > 365:
                await update.message.reply_text("❌ Los días deben estar entre 1 y 365")
                return
            
            key = self.key_manager.generate_key(monto, dias)
            
            if key:
                await update.message.reply_text(
                    "✅ *CLAVE GENERADA*\n"
                    "━━━━━━━━━━━━━━━━━━━\n\n"
                    f"🔑 Clave: `{key}`\n"
                    f"💰 Monto: Gs. {monto:,}\n"
                    f"📅 Válida: {dias} días\n\n"
                    "_Comparte esta clave con el usuario_",
                    parse_mode='Markdown'
                )
            else:
                await update.message.reply_text("❌ Error generando clave")
                
        except ValueError:
            await update.message.reply_text("❌ Valores inválidos")
    
    async def ver_usuarios(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /ver_usuarios - Lista usuarios"""
        user = update.effective_user
        
        if not self.user_manager.is_admin(user.id):
            await update.message.reply_text("❌ No autorizado")
            return
        
        users = self.user_manager.get_all_users()
        
        if not users:
            await update.message.reply_text("📭 No hay usuarios registrados")
            return
        
        msg = "👥 *USUARIOS REGISTRADOS*\n"
        msg += "━━━━━━━━━━━━━━━━━━━\n\n"
        
        for user_data in users[:20]:  # Máximo 20
            msg += f"👤 *{user_data.get('first_name', 'N/A')}*"
            if user_data.get('username'):
                msg += f" (@{user_data['username']})"
            msg += f"\n   ID: `{user_data.get('id', 'N/A')}`\n"
            
            if user_data.get('successful_recharges', 0) > 0:
                msg += f"   ✅ Recargas: {user_data['successful_recharges']}\n"
                msg += f"   💰 Total: Gs. {user_data.get('total_amount', 0):,}\n"
            
            if user_data.get('active_key'):
                balance = self.key_manager.get_remaining_balance(user_data['active_key'])
                msg += f"   🔑 Clave: {user_data['active_key']}\n"
                msg += f"   💳 Saldo: Gs. {balance:,}\n"
            
            if user_data.get('is_blocked'):
                msg += "   🔴 BLOQUEADO\n"
            
            msg += "\n"
        
        msg += f"━━━━━━━━━━━━━━━━━━━\n"
        msg += f"📊 *Total usuarios:* {len(users)}"
        
        await update.message.reply_text(msg[:4000], parse_mode='Markdown')
    
    async def ver_claves(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /ver_claves - Lista claves activas"""
        user = update.effective_user
        
        if not self.user_manager.is_admin(user.id):
            await update.message.reply_text("❌ No autorizado")
            return
        
        active_keys = self.key_manager.get_active_keys()
        
        if not active_keys:
            await update.message.reply_text("📭 No hay claves activas")
            return
        
        msg = "🔑 *CLAVES ACTIVAS*\n"
        msg += "━━━━━━━━━━━━━━━━━━━\n\n"
        
        total_available = 0
        total_used = 0
        
        for key, data in list(active_keys.items())[:100]:  # Máximo 15
            balance = self.key_manager.get_remaining_balance(key)
            expires = datetime.fromisoformat(data['expires'])
            days_left = (expires - datetime.now()).days
            
            total_available += balance
            total_used += data.get('used_amount', 0)
            
            msg += f"🔑 `{key}`\n"
            msg += f"   💰 Saldo: Gs. {balance:,}\n"
            msg += f"   💸 Usado: Gs. {data.get('used_amount', 0):,}\n"
            msg += f"   📅 Expira en: {days_left} días\n"
            
            if data.get('used_by'):
                user_info = self.user_manager.get_user(data['used_by'])
                if user_info:
                    msg += f"   👤 Usuario: {user_info.get('first_name', 'N/A')}\n"
            
            msg += "\n"
        
        msg += f"━━━━━━━━━━━━━━━━━━━\n"
        msg += f"📊 *Resumen:*\n"
        msg += f"• Claves activas: {len(active_keys)}\n"
        msg += f"• Saldo disponible: Gs. {total_available:,}\n"
        msg += f"• Total usado: Gs. {total_used:,}"
        
        await update.message.reply_text(msg[:4000], parse_mode='Markdown')
    
    async def stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /stats - Estadísticas del sistema"""
        user = update.effective_user
        
        if not self.user_manager.is_admin(user.id):
            await update.message.reply_text("❌ No autorizado")
            return
        
        user_stats = self.user_manager.get_stats()
        key_stats = self.key_manager.get_stats()
        
        # Cargar historial para estadísticas adicionales
        history = self._load_all_history()
        today_recharges = 0
        today_amount = 0
        
        today = datetime.now().date()
        for trans in history:
            trans_date = datetime.fromisoformat(trans['timestamp']).date()
            if trans_date == today and trans['status'] == "SUCCESS":
                today_recharges += 1
                today_amount += trans['amount']
        
        msg = "📊 *ESTADÍSTICAS DEL SISTEMA*\n"
        msg += "━━━━━━━━━━━━━━━━━━━\n\n"
        
        msg += "📅 *HOY*\n"
        msg += f"• Recargas: {today_recharges}\n"
        msg += f"• Monto: Gs. {today_amount:,}\n\n"
        
        msg += "👥 *USUARIOS*\n"
        msg += f"• Total: {user_stats['total_users']}\n"
        msg += f"• Activos: {user_stats['active_users']}\n"
        msg += f"• Bloqueados: {user_stats['blocked_users']}\n\n"
        
        msg += "🔑 *CLAVES*\n"
        msg += f"• Total: {key_stats['total_keys']}\n"
        msg += f"• Activas: {key_stats['active_keys']}\n"
        msg += f"• Generado: Gs. {key_stats['total_generated']:,}\n"
        msg += f"• Usado: Gs. {key_stats['total_used']:,}\n"
        msg += f"• Disponible: Gs. {key_stats['total_remaining']:,}\n\n"
        
        msg += "📈 *RECARGAS TOTALES*\n"
        msg += f"• Total: {user_stats['total_recharges']}\n"
        msg += f"• Monto: Gs. {user_stats['total_amount']:,}\n"
        
        if user_stats['total_recharges'] > 0:
            avg = user_stats['total_amount'] / user_stats['total_recharges']
            msg += f"• Promedio: Gs. {avg:,.0f}"
        
        await update.message.reply_text(msg, parse_mode='Markdown')
    
    async def actualizar_paquetes(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /actualizar_paquetes - Prueba consulta de paquetes"""
        user = update.effective_user
        
        if not self.user_manager.is_admin(user.id):
            await update.message.reply_text("❌ No autorizado")
            return
        
        if len(context.args) == 0:
            await update.message.reply_text(
                "❌ Uso: /actualizar_paquetes NUMERO\n"
                "Ejemplo: `/actualizar_paquetes 0981234567`",
                parse_mode='Markdown'
            )
            return
        
        number = context.args[0]
        
        if not await self.ensure_auth():
            await update.message.reply_text("❌ Error de autenticación")
            return
        
        msg = await update.message.reply_text("🔍 Consultando paquetes...")
        
        success, packages, error = self.tigo_api.get_packages(number)
        
        if not success:
            await msg.edit_text(f"❌ Error: {error}")
            return
        
        # Organizar y mostrar
        organized = self.package_manager.organize_packages(packages)
        
        text = f"📦 *PAQUETES PARA {number}*\n"
        text += "━━━━━━━━━━━━━━━━━━━\n\n"
        
        for category, packs in organized.items():
            text += f"*{category}* ({len(packs)} paquetes)\n"
            for p in packs[:3]:  # Mostrar solo 3 por categoría
                text += f"• {p['name']} - Gs. {p['amount']:,}\n"
            if len(packs) > 3:
                text += f"  _...y {len(packs)-3} más_\n"
            text += "\n"
        
        text += f"━━━━━━━━━━━━━━━━━━━\n"
        text += f"Total: {len(packages)} paquetes"
        
        await msg.edit_text(text[:4000], parse_mode='Markdown')
    
    async def historial_usuario(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Comando /historial_usuario ID - Ve el historial de un usuario específico"""
        user = update.effective_user
        
        if not self.user_manager.is_admin(user.id):
            await update.message.reply_text("❌ No autorizado")
            return
        
        if len(context.args) == 0:
            await update.message.reply_text(
                "❌ Uso: /historial_usuario ID_USUARIO\n"
                "Ejemplo: `/historial_usuario 123456789`",
                parse_mode='Markdown'
            )
            return
        
        try:
            target_user_id = int(context.args[0])
            
            # Obtener información del usuario
            target_user = self.user_manager.get_user(target_user_id)
            if not target_user:
                await update.message.reply_text("❌ Usuario no encontrado")
                return
            
            # Cargar historial del usuario
            history = self._load_user_history(target_user_id)
            
            msg = f"📋 *HISTORIAL DE {target_user.get('first_name', 'Usuario')}*\n"
            msg += f"ID: `{target_user_id}` | @{target_user.get('username', 'N/A')}\n"
            msg += "━━━━━━━━━━━━━━━━━━━\n\n"
            
            if not history:
                msg += "📭 Sin recargas registradas"
            else:
                # Mostrar últimas 15 transacciones
                for trans in history[:15]:
                    timestamp = datetime.fromisoformat(trans['timestamp'])
                    status = "✅" if trans['status'] == "SUCCESS" else "❌"
                    
                    msg += f"{status} {timestamp.strftime('%d/%m %H:%M')} - "
                    msg += f"{trans['destination']} - {trans.get('package_name', 'N/A')[:20]}\n"
                    msg += f"   Gs. {trans['amount']:,}\n"
                    
                    if trans['status'] == "FAILED":
                        msg += f"   ↳ {trans.get('error', 'Error')[:40]}\n"
                
                # Estadísticas
                total_success = sum(1 for t in history if t['status'] == "SUCCESS")
                total_amount = sum(t['amount'] for t in history if t['status'] == "SUCCESS")
                
                msg += f"\n━━━━━━━━━━━━━━━━━━━\n"
                msg += f"📊 Total: {len(history)} recargas\n"
                msg += f"✅ Exitosas: {total_success}\n"
                msg += f"💰 Total: Gs. {total_amount:,}"
            
            # Información de clave activa
            active_key = target_user.get('active_key')
            if active_key:
                balance = self.key_manager.get_remaining_balance(active_key)
                msg += f"\n\n🔑 Clave activa: `{active_key}`\n"
                msg += f"💳 Saldo: Gs. {balance:,}"
            
            await update.message.reply_text(msg[:4000], parse_mode='Markdown')
            
        except ValueError:
            await update.message.reply_text("❌ ID de usuario inválido")
    
    # ============ CALLBACKS HANDLERS ============
    
    async def button_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Maneja los callbacks de los botones del menú principal"""
        query = update.callback_query
        await query.answer()
        
        # Callbacks de admin
        if query.data == 'admin_genkey':
            await query.message.reply_text(
                "🔐 *GENERAR CLAVE*\n\n"
                "Usa el comando:\n"
                "`/generar_clave MONTO DIAS`\n\n"
                "Ejemplo:\n"
                "`/generar_clave 100000 30`",
                parse_mode='Markdown'
            )
        elif query.data == 'admin_stats':
            # Reutilizar el comando stats
            await self.stats(update, context)
        elif query.data == 'admin_users':
            await self.ver_usuarios(update, context)
        elif query.data == 'admin_test_packages':
            await query.message.reply_text(
                "📦 *PROBAR PAQUETES*\n\n"
                "Usa el comando:\n"
                "`/actualizar_paquetes NUMERO`\n\n"
                "Ejemplo:\n"
                "`/actualizar_paquetes 0981234567`",
                parse_mode='Markdown'
            )
        
        # Callbacks de usuario
        elif query.data == 'user_recharge':
            # Iniciar proceso de recarga
            await query.message.reply_text("Iniciando proceso de recarga...")
            await self.recarga(update, context)
        elif query.data == 'user_balance':
            await self.misaldo(update, context)
    
    async def cancelar(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Comando /cancelar - Cancela operación actual"""
        user = update.effective_user
        
        if user.id in self.user_sessions:
            del self.user_sessions[user.id]
        
        if user.id in self.admin_sessions:
            del self.admin_sessions[user.id]
        
        await update.message.reply_text("❌ Operación cancelada")
        return ConversationHandler.END
    
    # ============ MÉTODOS AUXILIARES ============
    
    def _create_progress_bar(self, percentage: float, length: int = 10) -> str:
        """Crea una barra de progreso visual"""
        filled = int(length * percentage / 100)
        empty = length - filled
        return "▓" * filled + "░" * empty
    
    def _save_to_history(self, user_id: int, destination: str, package: Dict, 
                        success: bool, result_data: Dict, error: str) -> None:
        """Guarda la transacción en el historial"""
        try:
            # Cargar historial existente
            if os.path.exists(HISTORY_FILE):
                with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                    history = json.load(f)
            else:
                history = []
            
            # Agregar nueva transacción
            transaction = {
                "timestamp": datetime.now().isoformat(),
                "user_id": user_id,
                "destination": destination,
                "package_id": package['id'],
                "package_name": package['name'],
                "amount": package['amount'],
                "status": "SUCCESS" if success else "FAILED",
                "order_id": result_data.get('orderId', '') if result_data else '',
                "transaction_id": result_data.get('transactionId', '') if result_data else '',
                "error": error or ""
            }
            
            history.insert(0, transaction)  # Agregar al inicio
            
            # Limitar el historial
            history = history[:10000]
            
            # Guardar historial
            with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
                json.dump(history, f, ensure_ascii=False, indent=2)
                
        except Exception as e:
            logger.error(f"Error al guardar en historial: {e}")
    
    def _load_user_history(self, user_id: int) -> List[Dict]:
        """Carga el historial de un usuario específico"""
        if not os.path.exists(HISTORY_FILE):
            return []
        
        try:
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                all_history = json.load(f)
            
            # Filtrar por usuario
            user_history = [t for t in all_history if t.get('user_id') == user_id]
            return user_history
            
        except Exception as e:
            logger.error(f"Error cargando historial del usuario {user_id}: {e}")
            return []
    
    def _load_all_history(self) -> List[Dict]:
        """Carga todo el historial"""
        if not os.path.exists(HISTORY_FILE):
            return []
        
        try:
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error cargando historial: {e}")
            return []
    
    def run(self):
        """Ejecuta el bot"""
        logger.info("Configurando bot Tigo...")
        
        # Inicialización asíncrona
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        if not loop.run_until_complete(self.initialize_auth()):
            logger.error("No se pudo inicializar el sistema")
            return
        
        # Crear aplicación
        application = Application.builder().token(BOT_TOKEN).build()
        
        # Configurar comandos del bot
        loop.run_until_complete(self.setup_bot_commands(application))
        
        # Conversación de recarga
        conv_handler = ConversationHandler(
            entry_points=[CommandHandler('recarga', self.recarga)],
            states={
                WAITING_DESTINATION: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, self.receive_destination)
                ],
                WAITING_CATEGORY: [
                    CallbackQueryHandler(self.receive_category, pattern='^(cat_|cancel)')
                ],
                WAITING_PACKAGE: [
                    CallbackQueryHandler(self.receive_package, pattern='^(pack_|back_to_categories|cancel)')
                ],
                WAITING_CONFIRM: [
                    CallbackQueryHandler(self.confirm_recharge, pattern='^confirm_')
                ]
            },
            fallbacks=[CommandHandler('cancelar', self.cancelar)]
        )
        
        # Registrar comandos básicos
        application.add_handler(CommandHandler("start", self.start))
        application.add_handler(CommandHandler("ayuda", self.ayuda))
        application.add_handler(CommandHandler("activar", self.activar))
        application.add_handler(CommandHandler("misaldo", self.misaldo))
        application.add_handler(CommandHandler("historial", self.historial))
        
        # Registrar comandos admin
        application.add_handler(CommandHandler("generar_clave", self.generar_clave))
        application.add_handler(CommandHandler("ver_usuarios", self.ver_usuarios))
        application.add_handler(CommandHandler("ver_claves", self.ver_claves))
        application.add_handler(CommandHandler("stats", self.stats))
        application.add_handler(CommandHandler("historial_usuario", self.historial_usuario))
        application.add_handler(CommandHandler("actualizar_paquetes", self.actualizar_paquetes))
        application.add_handler(CommandHandler("ver_ordenes_fallidas", self.ver_ordenes_fallidas))
        application.add_handler(CommandHandler("verificar_orden", self.verificar_orden))
        application.add_handler(CommandHandler("restart", self.restart_bot))
        application.add_handler(CommandHandler("status", self.status_bot))
        # Registrar conversación
        application.add_handler(conv_handler)
        
        # Registrar callback handler para botones del menú
        application.add_handler(CallbackQueryHandler(self.button_callback))
        
        logger.info("=" * 60)
        logger.info("BOT TIGO INICIADO CORRECTAMENTE")
        logger.info(f"Versión: 1.0 - Sistema Tigo")
        logger.info("=" * 60)
        
        # Iniciar polling
        application.run_polling(drop_pending_updates=True)


def main():
    """Función principal"""
    try:
        bot = TelegramTigoBot()
        bot.run()
    except KeyboardInterrupt:
        logger.info("\nBot detenido por el usuario")
    except Exception as e:
        logger.error(f"Error fatal: {e}")
        logger.error(traceback.format_exc())


if __name__ == "__main__":
    main()
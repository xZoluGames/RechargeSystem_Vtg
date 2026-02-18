#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
package_manager.py - Gestión y categorización de paquetes Tigo
"""

import logging
from typing import List, Dict, Tuple
from datetime import datetime

from config import PACKAGE_CATEGORIES

logger = logging.getLogger(__name__)

class PackageManager:
    """Gestiona y categoriza los paquetes de Tigo"""
    
    def __init__(self):
        self.categories = PACKAGE_CATEGORIES
        self.last_packages = {}  # Cache temporal por número
    
    def categorize_package(self, package: Dict) -> str:
        """
        Categoriza un paquete según su nombre y descripción
        
        Args:
            package: Diccionario con info del paquete
            
        Returns:
            Nombre de la categoría
        """
        name = package.get('name', '').upper()
        description = package.get('description', '').upper()
        combined = f"{name} {description}"
        
        for category, keywords in self.categories.items():
            for keyword in keywords:
                if keyword.upper() in combined:
                    return category
        
        return "OTROS"
    
    def organize_packages(self, packages: List[Dict]) -> Dict[str, List[Dict]]:
        """
        Organiza los paquetes por categorías
        
        Args:
            packages: Lista de paquetes de la API
            
        Returns:
            Diccionario con categorías como llaves y listas de paquetes
        """
        organized = {cat: [] for cat in self.categories.keys()}
        
        for package in packages:
            category = self.categorize_package(package)
            organized[category].append(package)
        
        # Eliminar categorías vacías
        organized = {k: v for k, v in organized.items() if v}
        
        # Ordenar paquetes por precio dentro de cada categoría
        for category in organized:
            organized[category].sort(key=lambda x: x.get('amount', 0))
        
        logger.info(f"Paquetes organizados: {', '.join([f'{k}({len(v)})' for k, v in organized.items()])}")
        
        return organized
    
    def format_package_name(self, package: Dict) -> str:
        """
        Formatea el nombre del paquete para mostrar
        
        Args:
            package: Diccionario del paquete
            
        Returns:
            Nombre formateado
        """
        name = package.get('name', 'Sin nombre')
        amount = package.get('amount', 0)
        
        # Acortar nombres muy largos
        if len(name) > 25:
            name = name[:22] + "..."
        
        return f"{name} - Gs. {amount:,}"
    
    def format_package_details(self, package: Dict) -> str:
        """
        Formatea los detalles del paquete para confirmación
        
        Args:
            package: Diccionario del paquete
            
        Returns:
            Detalles formateados
        """
        details = []
        
        if package.get('description'):
            details.append(f"📝 {package['description']}")
        
        if package.get('validity'):
            details.append(f"⏰ Validez: {package['validity']}")
        
        if package.get('category'):
            details.append(f"📂 Categoría: {package['category']}")
        
        return "\n".join(details) if details else "Sin detalles adicionales"
    
    def search_package_by_id(self, packages: List[Dict], package_id: str) -> Dict:
        """
        Busca un paquete por su ID
        
        Args:
            packages: Lista de paquetes
            package_id: ID del paquete
            
        Returns:
            Paquete encontrado o None
        """
        for package in packages:
            if package.get('id') == package_id:
                return package
        return None
    
    def get_packages_by_price_range(self, packages: List[Dict], min_price: int, max_price: int) -> List[Dict]:
        """
        Filtra paquetes por rango de precio
        
        Args:
            packages: Lista de paquetes
            min_price: Precio mínimo
            max_price: Precio máximo
            
        Returns:
            Lista de paquetes filtrados
        """
        filtered = []
        
        for package in packages:
            amount = package.get('amount', 0)
            if min_price <= amount <= max_price:
                filtered.append(package)
        
        return sorted(filtered, key=lambda x: x.get('amount', 0))
    
    def store_packages_for_number(self, number: str, packages: List[Dict]):
        """
        Almacena temporalmente los paquetes de un número
        
        Args:
            number: Número de teléfono
            packages: Lista de paquetes
        """
        self.last_packages[number] = {
            'timestamp': datetime.now(),
            'packages': packages
        }
        
        # Limpiar cache viejo (más de 1 hora)
        current_time = datetime.now()
        to_remove = []
        
        for num, data in self.last_packages.items():
            if (current_time - data['timestamp']).seconds > 3600:
                to_remove.append(num)
        
        for num in to_remove:
            del self.last_packages[num]
    
    def get_cached_packages(self, number: str) -> List[Dict]:
        """
        Obtiene paquetes cacheados para un número
        
        Args:
            number: Número de teléfono
            
        Returns:
            Lista de paquetes o None si no hay cache
        """
        if number in self.last_packages:
            data = self.last_packages[number]
            # Verificar que no sea muy viejo (máx 30 min)
            if (datetime.now() - data['timestamp']).seconds < 1800:
                return data['packages']
        
        return None
#!/bin/bash
BOT_DIR="$HOME/recargas_bot_tigo"
LOG_FILE="$BOT_DIR/logs/watcher.log"

echo "$(date): Iniciando watcher para recargas_bot_tigo" >> "$LOG_FILE"

while true; do
    inotifywait -r -e modify,create,delete \
        --exclude '(logs/|\.pyc$|__pycache__|\.git)' \
        "$BOT_DIR" 2>/dev/null
    
    echo "$(date): Cambios detectados. Reiniciando servicio..." >> "$LOG_FILE"
    sudo systemctl restart recargas_bot_tigo.service
    echo "$(date): Servicio reiniciado" >> "$LOG_FILE"
    sleep 5
done

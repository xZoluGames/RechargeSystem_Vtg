7) Comandos útiles (cheat-sheet)

Estado:

systemctl status recargas_bot_tigo.service
systemctl status recargas_watch_tigo.service


Iniciar / detener / reiniciar:

sudo systemctl start recargas_bot_tigo.service
sudo systemctl stop recargas_bot_tigo.service
sudo systemctl restart recargas_bot_tigo.service


Habilitar / deshabilitar al arranque:

sudo systemctl enable recargas_bot_tigo.service
sudo systemctl disable recargas_bot_tigo.service


Logs en vivo:

journalctl -u recargas_bot_tigo.service -f
journalctl -u recargas_watch_tigo.service -f


Ver archivos de log directos:

tail -f /home/administrator/recargas_bot_tigo/bot.log
tail -f /home/administrator/recargas_bot_tigo/bot.err


Si editas un .service:

sudo systemctl daemon-reload
sudo systemctl restart recargas_bot_tigo.service
sudo systemctl restart recargas_watch_tigo.service
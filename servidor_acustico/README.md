# Servidor acústico
API en FastAPI, base de datos PostgreSQL, broker Mosquitto y página web con Nginx.

## Cómo usarlo
1. Copiar `.env.example` como `.env` y completar las claves.
2. Crear los usuarios MQTT en `mosquitto/config/passwd` con `mosquitto_passwd`.
3. Crear `mosquitto/config/psk.txt` según `psk.example.txt`.
4. Generar los certificados TLS con Certbot en `certbot/conf`.
5. Ejecutar `docker compose up -d --build`.

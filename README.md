# Sistema IoT de Monitoreo Acústico

**Universidad Tecnológica de Panamá**
**Materia:** Desarrollo De Software VIII
**Profesor:** Kexy Rodríguez

## Integrantes
- Jonathan Lasso
- Ricardo Defreitas
- Guillermo Siuki
- Victor Rivas
- Maryennis Deans

## Introducción
El ruido en un salón puede afectar la concentración durante clases y exámenes. Este proyecto mide el nivel de ruido de un aula con un ESP32, genera alertas cuando supera los límites y envía los datos a un servidor para verlos en una página web.

## Estructura del repositorio
| Carpeta | Contenido |
|---|---|
| `codigo_esp32/` | Código MicroPython del dispositivo |
| `servidor_acustico/` | API, base de datos, broker MQTT y página web |

## Funcionamiento
1. El ESP32 capta el sonido con un micrófono INMP441 (o usa un potenciómetro en modo simulación).
2. Calcula el nivel de ruido y activa LEDs y buzzer según los umbrales.
3. Muestra la información en una pantalla OLED.
4. Envía los datos por MQTT al servidor.
5. El servidor los guarda y los muestra en la página web.

Tiene dos modos: **CLASE** y **EXAMEN**, este último con límites más estrictos.

## Cómo usarlo
### ESP32
1. Copiar `claves_example.py` como `claves.py` y completar los datos.
2. Subir todos los archivos `.py` a la placa.
3. Reiniciar el ESP32.

### Servidor
1. Copiar `.env.example` como `.env` y completar las claves.
2. Configurar los usuarios MQTT, `psk.txt` y los certificados (ver el README de la carpeta).
3. Ejecutar `docker compose up -d --build`.

## Conceptos importantes
- **IoT:** objetos conectados a internet que envían y reciben datos.
- **ESP32:** microcontrolador con WiFi integrado.
- **MQTT:** protocolo ligero para enviar mensajes entre dispositivos.
- **TLS:** cifrado que protege la comunicación.
- **API:** puente entre la página web y los datos.
- **PostgreSQL:** base de datos donde se guardan lecturas y alarmas.
- **Docker:** herramienta para ejecutar los servicios en contenedores.
- **Variables de entorno (`.env`):** forma de guardar claves fuera del código.

## Seguridad
Las claves y certificados no se incluyen en el repositorio; están excluidos mediante `.gitignore`.

## Conclusión
El proyecto integra hardware, comunicación en red, base de datos y una interfaz web para vigilar el ruido en un aula.


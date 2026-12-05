# config.py - Configuración central del nodo IoT
import claves  # claves.py no se sube a GitHub

MODO_SIMULACION = False  # True = Potenciómetro | False = Micrófono I2S INMP441

# --- Identificación y Red WiFi ---
DEVICE_ID = "esp32_aula_01"
AULA_SLUG = "aula132"
WIFI_SSID = claves.WIFI_SSID
WIFI_PASS = claves.WIFI_PASS

# --- Broker MQTT Seguro (Google Cloud) ---
MQTT_BROKER = "acustica.rdefreitas.com"
MQTT_PORT = 8883
MQTT_USER = claves.MQTT_USER
MQTT_PASS = claves.MQTT_PASS

# Llave Precompartida (TLS-PSK) - Debe coincidir con mosquitto/config/psk.txt
PSK_IDENTITY = claves.PSK_IDENTITY
PSK_KEY_HEX = claves.PSK_KEY_HEX

# Tópicos MQTT
TOPIC_BASE = f"utp/{AULA_SLUG}/acustica"
TOPIC_TELEMETRIA = f"{TOPIC_BASE}/telemetria"
TOPIC_EVENTOS = f"{TOPIC_BASE}/eventos"
TOPIC_COMANDOS = f"{TOPIC_BASE}/comandos"
TOPIC_ESTADO = f"{TOPIC_BASE}/estado"

# --- Búfer Offline en Flash (Store-and-Forward) ---
BUFFER_ARCHIVO = "buffer_offline.jsonl"
BUFFER_MAX_REGISTROS = 500

# --- Pines de Hardware ---
PIN_POT = 34
PIN_I2S_WS = 25
PIN_I2S_SCK = 26
PIN_I2S_SD = 33

PIN_OLED_SDA = 21
PIN_OLED_SCL = 22

PIN_LED_VERDE = 18
PIN_LED_AMARILLO = 19
PIN_LED_ROJO = 23
PIN_BUZZER = 27
PIN_BOTON = 14

# --- Parámetros de Adquisición de Audio ---
SAMPLE_RATE = 16000       # 16 kHz (Nyquist = 8 kHz)
VENTANA_MUESTRAS = 1024   # 64 ms por ventana
CALIBRACION_DB = 120.0    # Offset para convertir dBFS a dB SPL aproximados

# --- Perfiles de Operación ---
PERFILES = {
    "CLASE": {
        "umbral_voz_db": 60.0,
        "umbral_ruido_db": 65.0,
        "umbral_critico_db": 80.0,
        "histeresis_db": 4.0,
        "tiempo_aviso_ms": 3000,
        "tiempo_alerta_ms": 5000,
        "tiempo_critico_ms": 5000,
        "tiempo_cooldown_ms": 10000
    },
    "EXAMEN": {
        "umbral_voz_db": 48.0,
        "umbral_ruido_db": 52.0,
        "umbral_critico_db": 62.0,
        "histeresis_db": 3.0,
        "tiempo_aviso_ms": 1500,
        "tiempo_alerta_ms": 3000,
        "tiempo_critico_ms": 3000,
        "tiempo_cooldown_ms": 15000
    }
}
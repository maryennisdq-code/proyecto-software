# red_mqtt.py - Conectividad WiFi, NTP, MQTT TLS, LWT y Búfer Offline
import os
import time
import json
import ssl
import socket
import network
import ntptime
from umqtt.simple import MQTTClient
import config


class MQTTClientTLS(MQTTClient):
    """Extiende umqtt.simple para envolver el socket con TLS y SNI (server_hostname)."""
    def connect(self, clean_session=True, timeout=None):
        addr = socket.getaddrinfo(self.server, self.port)[0][-1]
        raw_sock = socket.socket()
        if timeout is not None:
            raw_sock.settimeout(timeout)
        raw_sock.connect(addr)

        if self.ssl:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.verify_mode = ssl.CERT_NONE
            self.sock = ctx.wrap_socket(raw_sock, server_hostname=self.server)
        else:
            self.sock = raw_sock

        # Reutiliza el protocolo MQTT estándar de umqtt.simple sobre self.sock cifrado
        premsg = bytearray(b"\x10\0\0\0\0\0")
        msg = bytearray(b"\x04MQTT\x04\x02\0\0")

        sz = 10 + 2 + len(self.client_id)
        msg[6] = clean_session << 1
        if self.user is not None:
            sz += 2 + len(self.user) + 2 + len(self.pswd)
            msg[6] |= 0xC0
        if self.keepalive:
            msg[7] |= self.keepalive >> 8
            msg[8] |= self.keepalive & 0x00FF
        if self.lw_topic:
            sz += 2 + len(self.lw_topic) + 2 + len(self.lw_msg)
            msg[6] |= 0x4 | (self.lw_qos & 0x1) << 3 | (self.lw_qos & 0x2) << 3
            msg[6] |= self.lw_retain << 5

        i = 1
        while sz > 0x7F:
            premsg[i] = (sz & 0x7F) | 0x80
            sz >>= 7
            i += 1
        premsg[i] = sz

        self.sock.write(premsg, i + 2)
        self.sock.write(msg)
        self._send_str(self.client_id)
        if self.lw_topic:
            self._send_str(self.lw_topic)
            self._send_str(self.lw_msg)
        if self.user is not None:
            self._send_str(self.user)
            self._send_str(self.pswd)

        resp = self.sock.read(4)
        assert resp[0] == 0x20 and resp[1] == 0x02
        if resp[3] != 0:
            raise OSError(resp[3])
        return resp[2] & 1


class ClienteRedMQTT:
    def __init__(self, on_comando_cb):
        self.wlan = network.WLAN(network.STA_IF)
        self.wlan.active(True)
        self.client = None
        self.conectado = False
        self.hora_sincronizada = False
        self.on_comando_cb = on_comando_cb
        self._ultimo_intento_ms = 0
        self.registros_en_cola = self._contar_registros_archivo()

    def _contar_registros_archivo(self):
        try:
            total = 0
            with open(config.BUFFER_ARCHIVO, "r") as f:
                for _ in f:
                    total += 1
            return total
        except OSError:
            return 0

    def obtener_timestamp_iso(self):
        if not self.hora_sincronizada:
            return None
        t = time.gmtime()
        return "{:04d}-{:02d}-{:02d}T{:02d}:{:02d}:{:02d}Z".format(
            t[0], t[1], t[2], t[3], t[4], t[5]
        )

    def sincronizar_ntp(self):
        if self.hora_sincronizada or not self.wlan.isconnected():
            return
        try:
            ntptime.settime()
            self.hora_sincronizada = True
            print("Reloj NTP sincronizado:", self.obtener_timestamp_iso())
        except Exception as e:
            print("Advertencia NTP:", e)

    def estado_texto(self):
        if not self.wlan.isconnected():
            return f"OFF:{self.registros_en_cola}" if self.registros_en_cola > 0 else "NO-WIFI"
        if not self.conectado:
            return f"BUF:{self.registros_en_cola}" if self.registros_en_cola > 0 else "NO-MQTT"
        if self.registros_en_cola > 0:
            return f"SYNC:{self.registros_en_cola}"
        return "TLS-OK"

    def conectar_wifi(self, timeout_s=10):
        if self.wlan.isconnected():
            self.sincronizar_ntp()
            return True
        print("Conectando a WiFi:", config.WIFI_SSID)
        self.wlan.connect(config.WIFI_SSID, config.WIFI_PASS)
        inicio = time.ticks_ms()
        while not self.wlan.isconnected():
            if time.ticks_diff(time.ticks_ms(), inicio) > timeout_s * 1000:
                print("Timeout conectando a WiFi")
                return False
            time.sleep_ms(200)
        print("WiFi conectado. IP:", self.wlan.ifconfig()[0])
        self.sincronizar_ntp()
        return True

    def _callback_mqtt(self, topic, msg):
        try:
            topico_str = topic.decode("utf-8")
            if topico_str == config.TOPIC_COMANDOS:
                data = json.loads(msg.decode("utf-8"))
                print("[MQTT CMD recibido]:", data)
                if self.on_comando_cb:
                    self.on_comando_cb(data)
        except Exception as e:
            print("Error procesando comando MQTT:", e)

    def conectar_mqtt(self):
        if not self.wlan.isconnected():
            self.conectado = False
            return False

        self.sincronizar_ntp()

        try:
            client = MQTTClientTLS(
                client_id=config.DEVICE_ID,
                server=config.MQTT_BROKER,
                port=config.MQTT_PORT,
                user=config.MQTT_USER,
                password=config.MQTT_PASS,
                keepalive=30,
                ssl=True
            )

            lwt_payload = json.dumps({"device_id": config.DEVICE_ID, "online": False})
            client.set_last_will(config.TOPIC_ESTADO, lwt_payload, retain=True, qos=1)
            client.set_callback(self._callback_mqtt)

            client.connect()
            client.subscribe(config.TOPIC_COMANDOS)

            online_payload = json.dumps({"device_id": config.DEVICE_ID, "online": True})
            client.publish(config.TOPIC_ESTADO, online_payload, retain=True, qos=1)

            self.client = client
            self.conectado = True
            print("Conectado a Broker MQTT TLS:", config.MQTT_BROKER)
            return True

        except Exception as e:
            print("Fallo conectando a MQTT:", e)
            self.conectado = False
            self.client = None
            return False

    def mantener_conexion(self):
        if self.conectado and self.client:
            try:
                self.client.check_msg()
                if self.registros_en_cola > 0:
                    self.procesar_cola_offline(max_por_ciclo=3)
                return True
            except Exception as e:
                print("Conexión MQTT perdida:", e)
                self.conectado = False
                self.client = None

        ahora = time.ticks_ms()
        if time.ticks_diff(ahora, self._ultimo_intento_ms) >= 5000:
            self._ultimo_intento_ms = ahora
            if not self.wlan.isconnected():
                self.conectar_wifi(timeout_s=3)
            if self.wlan.isconnected():
                return self.conectar_mqtt()
        return False

    def _guardar_en_buffer(self, topico, payload_str):
        if self.registros_en_cola >= config.BUFFER_MAX_REGISTROS:
            print("[BUFFER LLENO] Límite alcanzado en flash.")
            return False
        try:
            entrada = json.dumps({"t": topico, "p": payload_str})
            with open(config.BUFFER_ARCHIVO, "a") as f:
                f.write(entrada + "\n")
            self.registros_en_cola += 1
            return True
        except Exception as e:
            print("Error escribiendo en buffer flash:", e)
            return False

    def procesar_cola_offline(self, max_por_ciclo=3):
        if not self.conectado or not self.client or self.registros_en_cola == 0:
            return

        tmp_archivo = config.BUFFER_ARCHIVO + ".tmp"
        enviados = 0
        restantes = 0

        try:
            with open(config.BUFFER_ARCHIVO, "r") as f_in, open(tmp_archivo, "w") as f_out:
                for linea in f_in:
                    linea = linea.strip()
                    if not linea:
                        continue

                    if enviados < max_por_ciclo:
                        try:
                            item = json.loads(linea)
                            self.client.publish(item["t"], item["p"], retain=False, qos=0)
                            enviados += 1
                        except Exception as e:
                            print("Interrupción durante sincronización offline:", e)
                            self.conectado = False
                            f_out.write(linea + "\n")
                            restantes += 1
                            max_por_ciclo = 0
                    else:
                        f_out.write(linea + "\n")
                        restantes += 1

            os.remove(config.BUFFER_ARCHIVO)
            if restantes > 0:
                os.rename(tmp_archivo, config.BUFFER_ARCHIVO)
            else:
                os.remove(tmp_archivo)

            self.registros_en_cola = restantes
            if enviados > 0:
                print(f"[SYNC OFFLINE] Enviados: {enviados} | Pendientes: {restantes}")

        except OSError as e:
            print("Error gestionando archivo temporal de buffer:", e)
            self.registros_en_cola = self._contar_registros_archivo()

    def publicar_json(self, topico, diccionario, retain=False, guardar_si_offline=True):
        payload = json.dumps(diccionario)

        if self.conectado and self.client and self.registros_en_cola == 0:
            try:
                self.client.publish(topico, payload, retain=retain, qos=0)
                return True
            except Exception as e:
                print("Error publicando directo en", topico, ":", e)
                self.conectado = False

        if guardar_si_offline:
            guardado = self._guardar_en_buffer(topico, payload)
            if guardado:
                print(f"[OFFLINE BUFFER] Guardado ({self.registros_en_cola}/{config.BUFFER_MAX_REGISTROS})")
            return guardado

        return False
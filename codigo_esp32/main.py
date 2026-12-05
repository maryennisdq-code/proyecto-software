# main.py - Bucle principal del nodo de monitoreo acústico IoT
import time
import gc
import machine
import config
from audio import ProcesadorAudio, TIENE_ULAB
from alarmas import GestorAlarmas
from pantalla import PantallaOLED
from red_mqtt import ClienteRedMQTT


def main():
    machine.freq(240000000)
    inicio_sistema_ms = time.ticks_ms()
    print("Iniciando Nodo Acústico IoT:", config.DEVICE_ID)

    audio = ProcesadorAudio(simulacion=config.MODO_SIMULACION)
    alarmas = GestorAlarmas()
    oled = PantallaOLED()

    def procesar_comando_remoto(cmd):
        accion = str(cmd.get("accion", "")).upper()
        if accion == "CONFIGURAR":
            alarmas.aplicar_configuracion_remota(
                modo=cmd.get("modo"),
                umbral_ruido=cmd.get("umbral_ruido_db"),
                umbral_critico=cmd.get("umbral_critico_db"),
                confirmar=bool(cmd.get("confirmar_alarma", False))
            )

    red = ClienteRedMQTT(on_comando_cb=procesar_comando_remoto)
    oled.mostrar(35.0, False, alarmas.modo, alarmas.estado, "WIFI...")
    red.conectar_wifi()
    red.conectar_mqtt()

    ultimo_ciclo_audio = time.ticks_ms()
    ultimo_ciclo_oled = time.ticks_ms()
    ultimo_ciclo_telemetria = time.ticks_ms()

    suma_db = 0.0
    max_db_ventana = 0.0
    suma_zcr = 0.0
    muestras_ventana = 0
    voz_detectada_ventana = False
    estado_anterior = alarmas.estado

    datos = {"db": 35.0, "zcr": 0.0, "freq_dom": 0.0, "ratio_voz": 0.0, "voz_activa": False, "evento": "SILENCIO"}

    while True:
        try:
            ahora = time.ticks_ms()

            # 1. Mantener red MQTT, sincronizar búfer offline y recibir comandos
            red.mantener_conexion()

            # 2. Ciclo rápido (~64 ms): adquisición y máquina de estados de alarma
            if time.ticks_diff(ahora, ultimo_ciclo_audio) >= 64:
                ultimo_ciclo_audio = ahora
                umbral_voz = alarmas.perfil["umbral_voz_db"]
                datos = audio.leer_ventana(umbral_voz)
                estado = alarmas.actualizar(datos["db"], datos["voz_activa"])

                suma_db += datos["db"]
                if datos["db"] > max_db_ventana:
                    max_db_ventana = datos["db"]
                suma_zcr += datos["zcr"]
                muestras_ventana += 1
                if datos["voz_activa"]:
                    voz_detectada_ventana = True

                # Transición asíncrona de estado de alarma
                if estado != estado_anterior:
                    if estado in ("AVISO", "ALERTA", "CRITICO", "CONFIRMADA"):
                        tipo_ev = "ALARMA_CONFIRMADA" if estado == "CONFIRMADA" else (
                            "VOZ_EN_EXAMEN" if (alarmas.modo == "EXAMEN" and datos["voz_activa"]) else "RUIDO_SOSTENIDO"
                        )
                        payload_evento = {
                            "device_id": config.DEVICE_ID,
                            "tipo_evento": tipo_ev,
                            "severidad": estado,
                            "db_registrado": round(datos["db"], 1),
                            "duracion_s": round(alarmas.tiempo_sostenido_ms / 1000.0, 1),
                            "modo_activo": alarmas.modo,
                            "origen_accion": alarmas.ultimo_origen
                        }
                        ts_iso = red.obtener_timestamp_iso()
                        if ts_iso:
                            payload_evento["timestamp"] = ts_iso

                        red.publicar_json(config.TOPIC_EVENTOS, payload_evento)
                        print("[EVENTO MQTT]:", payload_evento)
                    estado_anterior = estado

            # 3. Ciclo medio (~250 ms): actualización de pantalla OLED
            if time.ticks_diff(ahora, ultimo_ciclo_oled) >= 250:
                ultimo_ciclo_oled = ahora
                oled.mostrar(
                    db=datos["db"],
                    voz_activa=datos["voz_activa"],
                    modo=alarmas.modo,
                    estado_alarma=alarmas.estado,
                    estado_red=red.estado_texto()
                )

            # 4. Ciclo de telemetría (cada 2000 ms) hacia MQTT
            if time.ticks_diff(ahora, ultimo_ciclo_telemetria) >= 2000:
                ultimo_ciclo_telemetria = ahora
                gc.collect()

                n = max(1, muestras_ventana)
                db_rms_prom = round(suma_db / n, 1)
                db_max_pico = round(max_db_ventana, 1)
                zcr_prom = round(suma_zcr / n, 3)

                try:
                    rssi = red.wlan.status("rssi") if red.wlan.isconnected() else -100
                except Exception:
                    rssi = -100

                payload_telemetria = {
                    "device_id": config.DEVICE_ID,
                    "modo": alarmas.modo,
                    "db_rms": db_rms_prom,
                    "db_max": db_max_pico,
                    "zcr": zcr_prom,
                    "voz_activa": voz_detectada_ventana,
                    "estado_alarma": alarmas.estado,
                    "salud": {
                        "uptime_s": time.ticks_diff(ahora, inicio_sistema_ms) // 1000,
                        "ram_libre_bytes": gc.mem_free(),
                        "wifi_rssi_dbm": rssi
                    }
                }
                ts_iso = red.obtener_timestamp_iso()
                if ts_iso:
                    payload_telemetria["timestamp"] = ts_iso

                red.publicar_json(config.TOPIC_TELEMETRIA, payload_telemetria)

                print(
                    "[Modo:{} | Red:{}] RMS:{:.1f}dB | Max:{:.1f}dB | ZCR:{:.3f} | Est:{}".format(
                        alarmas.modo, red.estado_texto(), db_rms_prom, db_max_pico, zcr_prom, alarmas.estado
                    )
                )

                suma_db = 0.0
                max_db_ventana = 0.0
                suma_zcr = 0.0
                muestras_ventana = 0
                voz_detectada_ventana = False

            time.sleep_ms(5)

        except Exception as e:
            print("Excepción recuperada en bucle principal:", e)
            time.sleep_ms(500)


if __name__ == "__main__":
    main()
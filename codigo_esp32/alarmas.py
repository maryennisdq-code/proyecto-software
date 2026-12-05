# alarmas.py - Gestión inteligente de alarmas con enclavamiento en estado CRITICO
import time
from machine import Pin, PWM
import config


class GestorAlarmas:
    ESTADOS = ("NORMAL", "AVISO", "ALERTA", "CRITICO", "CONFIRMADA")

    def __init__(self):
        self.led_verde = Pin(config.PIN_LED_VERDE, Pin.OUT)
        self.led_amarillo = Pin(config.PIN_LED_AMARILLO, Pin.OUT)
        self.led_rojo = Pin(config.PIN_LED_ROJO, Pin.OUT)

        self.buzzer = PWM(Pin(config.PIN_BUZZER))
        self.buzzer.duty(0)

        self.boton = Pin(config.PIN_BOTON, Pin.IN, Pin.PULL_UP)
        self._ultimo_rebote_ms = 0
        self.boton_presionado = False
        self.boton.irq(trigger=Pin.IRQ_FALLING, handler=self._isr_boton)

        self.modo = "CLASE"
        self.perfil = dict(config.PERFILES[self.modo])
        self.estado = "NORMAL"
        self.ultimo_origen = "AUTOMATICO"

        self.tiempo_sostenido_ms = 0
        self.tiempo_en_estado_ms = 0
        self.cooldown_restante_ms = 0
        self._ultimo_tick = time.ticks_ms()

    def _isr_boton(self, pin):
        ahora = time.ticks_ms()
        if time.ticks_diff(ahora, self._ultimo_rebote_ms) > 250:
            self._ultimo_rebote_ms = ahora
            self.boton_presionado = True

    def aplicar_configuracion_remota(self, modo=None, umbral_ruido=None, umbral_critico=None, confirmar=False):
        if modo and modo in config.PERFILES:
            self.modo = modo
            self.perfil = dict(config.PERFILES[modo])
            self.estado = "NORMAL"
            self.tiempo_sostenido_ms = 0
            self.tiempo_en_estado_ms = 0
            self.ultimo_origen = "REMOTO"

        if umbral_ruido is not None:
            self.perfil["umbral_ruido_db"] = float(umbral_ruido)
            self.perfil["umbral_voz_db"] = max(35.0, float(umbral_ruido) - 5.0)

        if umbral_critico is not None:
            self.perfil["umbral_critico_db"] = float(umbral_critico)

        if confirmar:
            self.confirmar_alarma(origen="REMOTO")

    def confirmar_alarma(self, origen="BOTON_FISICO"):
        if self.estado in ("AVISO", "ALERTA", "CRITICO"):
            self.estado = "CONFIRMADA"
            self.ultimo_origen = origen
            self.tiempo_sostenido_ms = 0
            self.tiempo_en_estado_ms = 0
            self.cooldown_restante_ms = self.perfil["tiempo_cooldown_ms"]
            self.buzzer.duty(0)
            return True
        return False

    def actualizar(self, db, voz_activa):
        ahora = time.ticks_ms()
        dt = time.ticks_diff(ahora, self._ultimo_tick)
        self._ultimo_tick = ahora

        # 1. Atender botón físico
        if self.boton_presionado:
            self.boton_presionado = False
            if self.estado in ("AVISO", "ALERTA", "CRITICO"):
                self.confirmar_alarma(origen="BOTON_FISICO")
            elif self.estado == "NORMAL":
                siguiente = "EXAMEN" if self.modo == "CLASE" else "CLASE"
                self.aplicar_configuracion_remota(modo=siguiente)
                self.ultimo_origen = "BOTON_FISICO"

        # 2. Gestionar tiempo de enfriamiento (cooldown tras confirmar)
        if self.cooldown_restante_ms > 0:
            self.cooldown_restante_ms = max(0, self.cooldown_restante_ms - dt)
            if self.cooldown_restante_ms == 0 and self.estado == "CONFIRMADA":
                self.estado = "NORMAL"
            self._actualizar_salidas(ahora)
            return self.estado

        # 3. Evaluar umbrales
        umbral_disparo = self.perfil["umbral_ruido_db"]
        umbral_critico = self.perfil["umbral_critico_db"]
        umbral_recuperacion = umbral_disparo - self.perfil["histeresis_db"]

        condicion_activa = (db >= umbral_disparo) or (self.modo == "EXAMEN" and voz_activa)

        if self.estado == "NORMAL":
            if condicion_activa:
                self.tiempo_sostenido_ms += dt
                if db >= umbral_critico and self.tiempo_sostenido_ms >= 1000:
                    self.estado = "CRITICO"
                    self.ultimo_origen = "AUTOMATICO"
                    self.tiempo_en_estado_ms = 0
                elif self.tiempo_sostenido_ms >= self.perfil["tiempo_aviso_ms"]:
                    self.estado = "AVISO"
                    self.ultimo_origen = "AUTOMATICO"
                    self.tiempo_en_estado_ms = 0
            else:
                self.tiempo_sostenido_ms = 0

        elif self.estado == "AVISO":
            if db < umbral_recuperacion and not (self.modo == "EXAMEN" and voz_activa):
                self.estado = "NORMAL"
                self.tiempo_sostenido_ms = 0
            else:
                self.tiempo_sostenido_ms += dt
                self.tiempo_en_estado_ms += dt
                if db >= umbral_critico or self.tiempo_en_estado_ms >= self.perfil["tiempo_alerta_ms"]:
                    self.estado = "ALERTA"
                    self.ultimo_origen = "AUTOMATICO"
                    self.tiempo_en_estado_ms = 0

        elif self.estado == "ALERTA":
            if db < umbral_recuperacion and not (self.modo == "EXAMEN" and voz_activa):
                self.estado = "NORMAL"
                self.tiempo_sostenido_ms = 0
            else:
                self.tiempo_sostenido_ms += dt
                self.tiempo_en_estado_ms += dt
                if db >= umbral_critico or self.tiempo_en_estado_ms >= self.perfil["tiempo_critico_ms"]:
                    self.estado = "CRITICO"
                    self.ultimo_origen = "AUTOMATICO"
                    self.tiempo_en_estado_ms = 0

        elif self.estado == "CRITICO":
            # ENCLAVADO: Permanece en CRITICO (LED rojo + buzzer) hasta confirmación física o remota
            self.tiempo_sostenido_ms += dt

        self._actualizar_salidas(ahora)
        return self.estado

    def _actualizar_salidas(self, ahora_ms):
        parpadeo_lento = (ahora_ms // 500) % 2 == 0
        parpadeo_rapido = (ahora_ms // 150) % 2 == 0

        self.led_verde.value(0)
        self.led_amarillo.value(0)
        self.led_rojo.value(0)
        self.buzzer.duty(0)

        if self.estado == "NORMAL":
            self.led_verde.value(1)
        elif self.estado == "AVISO":
            self.led_amarillo.value(1)
        elif self.estado == "ALERTA":
            self.led_amarillo.value(1 if parpadeo_lento else 0)
            if parpadeo_lento:
                self.buzzer.freq(1000)
                self.buzzer.duty(256)
        elif self.estado == "CRITICO":
            self.led_rojo.value(1)
            if parpadeo_rapido:
                self.buzzer.freq(2000)
                self.buzzer.duty(512)
        elif self.estado == "CONFIRMADA":
            self.led_rojo.value(1 if parpadeo_lento else 0)
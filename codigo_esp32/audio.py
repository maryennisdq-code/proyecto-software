import math
import array
from machine import Pin, ADC, I2S
import config

try:
    from ulab import numpy as np
    TIENE_ULAB = True
except ImportError:
    TIENE_ULAB = False


class ProcesadorAudio:
    def __init__(self, simulacion=False):
        self.simulacion = simulacion
        self.db_anterior = 40.0
        self.ventanas_voz_seguidas = 0
        self.ventanas_retencion_voz = 0

        if TIENE_ULAB:
            n = config.VENTANA_MUESTRAS
            self.ventana_hann = 0.5 - 0.5 * np.cos(2.0 * math.pi * np.arange(n) / (n - 1))
            self.df = config.SAMPLE_RATE / n  # 15.625 Hz por bin

        if self.simulacion:
            self.adc = ADC(Pin(config.PIN_POT))
            self.adc.atten(ADC.ATTN_11DB)
        else:
            self.num_bytes = config.VENTANA_MUESTRAS * 2
            self.buffer_crudo = bytearray(self.num_bytes)
            self.i2s = I2S(
                0,
                sck=Pin(config.PIN_I2S_SCK),
                ws=Pin(config.PIN_I2S_WS),
                sd=Pin(config.PIN_I2S_SD),
                mode=I2S.RX,
                bits=16,
                format=I2S.MONO,
                rate=config.SAMPLE_RATE,
                ibuf=self.num_bytes * 2
            )

    def leer_ventana(self, umbral_voz_db):
        if self.simulacion:
            return self._procesar_simulacion(umbral_voz_db)
        if TIENE_ULAB:
            return self._procesar_i2s_fft(umbral_voz_db)
        return self._procesar_i2s_basico(umbral_voz_db)

    def _procesar_simulacion(self, umbral_voz_db):
        raw = self.adc.read()
        db = 35.0 + (raw / 4095.0) * 60.0
        if db < umbral_voz_db:
            return {"db": round(db, 1), "zcr": 0.02, "freq_dom": 0.0, "ratio_voz": 0.0, "crest": 0.0, "voz_activa": False, "evento": "SILENCIO"}
        elif db < 76.0:
            return {"db": round(db, 1), "zcr": 0.14, "freq_dom": 320.0, "ratio_voz": 0.78, "crest": 0.15, "voz_activa": True, "evento": "VOZ"}
        else:
            return {"db": round(db, 1), "zcr": 0.35, "freq_dom": 2400.0, "ratio_voz": 0.30, "crest": 0.02, "voz_activa": False, "evento": "RUIDO_ALTO"}

    def _procesar_i2s_fft(self, umbral_voz_db):
        bytes_leidos = self.i2s.readinto(self.buffer_crudo)
        if not bytes_leidos:
            return {"db": 35.0, "zcr": 0.0, "freq_dom": 0.0, "ratio_voz": 0.0, "crest": 0.0, "voz_activa": False, "evento": "ERROR_SENSOR"}

        muestras = array.array("h", self.buffer_crudo)
        n = len(muestras)

        senal = np.array(muestras, dtype=np.float)
        senal = senal - np.mean(senal)

        # 1. RMS y dB
        rms = math.sqrt(float(np.mean(senal * senal)))
        dbfs = 20.0 * math.log10((rms + 1.0) / 32767.0)
        db = max(30.0, dbfs + config.CALIBRACION_DB)

        # 2. ZCR sin np.abs ni np.diff
        cruces = int(np.sum((senal[:-1] >= 0) != (senal[1:] >= 0)))
        zcr = cruces / (n - 1)

        # 3. FFT compatible con tupla (re, im) o arreglo complejo
        freq_dom = 0.0
        ratio_voz = 0.0
        ratio_agudos = 0.0
        crest_espectral = 0.0

        if db >= umbral_voz_db:
            senal_ventaneada = senal * self.ventana_hann
            res = np.fft.fft(senal_ventaneada)

            if isinstance(res, tuple):
                re, im = res
                potencia = (re[:n // 2] ** 2) + (im[:n // 2] ** 2)
            else:
                mitad = res[:n // 2]
                potencia = (np.real(mitad) ** 2) + (np.imag(mitad) ** 2)

            potencia[:5] = 0.0
            energia_total = float(np.sum(potencia)) + 1e-9
            potencia_max = float(np.max(potencia))
            bin_max = int(np.argmax(potencia))
            freq_dom = bin_max * self.df

            crest_espectral = potencia_max / energia_total
            ratio_voz = float(np.sum(potencia[19:218])) / energia_total      # 300-3400 Hz
            ratio_agudos = float(np.sum(potencia[224:480])) / energia_total  # 3500-7500 Hz

        # 4. Clasificación con filtro de aplausos y retención (hangover)
        salto_db = db - self.db_anterior
        self.db_anterior = db

        es_impulso = (salto_db >= 5.5) or (ratio_agudos > 0.18) or (crest_espectral < 0.06)
        es_vocal = (
            (db >= umbral_voz_db)
            and (not es_impulso)
            and (ratio_voz >= 0.58)
            and (crest_espectral >= 0.06)
            and (0.03 <= zcr <= 0.24)
            and (85.0 <= freq_dom <= 1100.0)
        )

        if es_impulso:
            self.ventanas_voz_seguidas = 0
        elif es_vocal:
            self.ventanas_voz_seguidas += 1
        else:
            self.ventanas_voz_seguidas = max(0, self.ventanas_voz_seguidas - 1)

        if db < umbral_voz_db and self.ventanas_retencion_voz == 0:
            voz_activa = False
            evento = "SILENCIO"
        elif es_impulso and self.ventanas_retencion_voz == 0:
            voz_activa = False
            evento = "APLAUSO_IMPULSO"
        elif self.ventanas_voz_seguidas >= 3:
            self.ventanas_retencion_voz = 10
            voz_activa = True
            evento = "VOZ"
        elif self.ventanas_retencion_voz > 0:
            self.ventanas_retencion_voz -= 1
            voz_activa = True
            evento = "VOZ"
        else:
            voz_activa = False
            evento = "RUIDO_ALTO"

        return {
            "db": round(db, 1),
            "zcr": round(zcr, 3),
            "freq_dom": round(freq_dom, 1),
            "ratio_voz": round(ratio_voz, 2),
            "crest": round(crest_espectral, 3),
            "voz_activa": voz_activa,
            "evento": evento
        }

    def _procesar_i2s_basico(self, umbral_voz_db):
        bytes_leidos = self.i2s.readinto(self.buffer_crudo)
        if not bytes_leidos:
            return {"db": 35.0, "zcr": 0.0, "freq_dom": 0.0, "ratio_voz": 0.0, "crest": 0.0, "voz_activa": False, "evento": "ERROR_SENSOR"}

        muestras = array.array("h", self.buffer_crudo)
        n = len(muestras)
        media = sum(muestras) / n

        suma_cuadrados = 0.0
        cruces = 0
        anterior = muestras[0] - media
        for i in range(n):
            actual = muestras[i] - media
            suma_cuadrados += actual * actual
            if i > 0 and ((actual >= 0 and anterior < 0) or (actual < 0 and anterior >= 0)):
                cruces += 1
            anterior = actual

        rms = math.sqrt(suma_cuadrados / n)
        dbfs = 20.0 * math.log10((rms + 1.0) / 32767.0)
        db = max(30.0, dbfs + config.CALIBRACION_DB)
        zcr = cruces / (n - 1)

        if db < umbral_voz_db:
            return {"db": round(db, 1), "zcr": round(zcr, 3), "freq_dom": 0.0, "ratio_voz": 0.0, "crest": 0.0, "voz_activa": False, "evento": "SILENCIO"}
        return {"db": round(db, 1), "zcr": round(zcr, 3), "freq_dom": 0.0, "ratio_voz": 0.0, "crest": 0.0, "voz_activa": True, "evento": "VOZ"}
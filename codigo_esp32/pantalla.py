# pantalla.py - Visualización local en OLED SSD1306 (128x64)
from machine import Pin, SoftI2C
import ssd1306
import config

class PantallaOLED:
    def __init__(self):
        try:
            i2c = SoftI2C(scl=Pin(config.PIN_OLED_SCL), sda=Pin(config.PIN_OLED_SDA))
            self.oled = ssd1306.SSD1306_I2C(128, 64, i2c)
            self.disponible = True
        except Exception as e:
            print("Advertencia OLED no detectada:", e)
            self.disponible = False

    def mostrar(self, db, voz_activa, modo, estado_alarma, estado_red="OFFLINE"):
        if not self.disponible:
            return
        try:
            self.oled.fill(0)
            # Encabezado: Modo y estado de red
            self.oled.text("MODO:{}".format(modo), 0, 0)
            self.oled.text(estado_red, 80, 0)
            self.oled.hline(0, 10, 128, 1)

            # Nivel sonoro principal
            self.oled.text("Nivel: {:.1f} dB".format(db), 0, 16)

            # Barra gráfica de nivel (35 dB a 95 dB -> 0 a 124 px)
            ancho = int(max(0, min(124, ((db - 35.0) / 60.0) * 124)))
            self.oled.rect(0, 27, 128, 8, 1)
            self.oled.fill_rect(2, 29, ancho, 4, 1)

            # Detección de voz y estado de alarma
            self.oled.text("Voz: {}".format("ACTIVA" if voz_activa else "No"), 0, 40)
            self.oled.text("Est: {}".format(estado_alarma), 0, 52)
            self.oled.show()
        except Exception as e:
            print("Error refrescando OLED:", e)
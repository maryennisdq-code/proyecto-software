import os
import io
import csv
import json
from datetime import datetime, timezone, timedelta
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from passlib.context import CryptContext
import jwt
import paho.mqtt.client as mqtt
import psycopg
from psycopg.rows import dict_row

DB_DSN = os.environ["DB_DSN"]
MQTT_BROKER = os.getenv("MQTT_BROKER", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "backend_user")
MQTT_PASS = os.environ["MQTT_PASS"]
JWT_SECRET = os.environ["JWT_SECRET"]
JWT_ALGORITHM = "HS256"

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer()
mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

RUTAS_DISPOSITIVOS = {
    "esp32_aula_01": "utp/aula132/acustica"
}


def obtener_conexion():
    return psycopg.connect(DB_DSN, row_factory=dict_row)


def verificar_token(credenciales: HTTPAuthorizationCredentials = Depends(security)) -> dict:
    try:
        return jwt.decode(credenciales.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sesión expirada")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token inválido")


def on_connect(client, userdata, flags, reason_code, properties):
    print(f"[MQTT] Conectado a {MQTT_BROKER}:{MQTT_PORT} (rc={reason_code})")
    client.subscribe("utp/+/acustica/telemetria")
    client.subscribe("utp/+/acustica/eventos")
    client.subscribe("utp/+/acustica/estado")


def on_message(client, userdata, msg):
    partes = msg.topic.split("/")
    if len(partes) != 4 or partes[0].lower() != "utp" or partes[2].lower() != "acustica":
        return

    aula_slug = partes[1]
    canal = partes[3].lower()
    prefijo_nodo = f"utp/{aula_slug}/acustica"

    try:
        data = json.loads(msg.payload.decode("utf-8"))
        device_id = data.get("device_id")
        if not device_id:
            device_id = next((k for k, v in RUTAS_DISPOSITIVOS.items() if v == prefijo_nodo), f"esp32_{aula_slug}")
        else:
            RUTAS_DISPOSITIVOS[device_id] = prefijo_nodo

        with obtener_conexion() as conn:
            with conn.cursor() as cur:
                if canal == "estado":
                    esta_online = bool(data.get("online", False))
                    cur.execute(
                        """
                        INSERT INTO dispositivos (device_id, nombre_aula, online, ultima_conexion)
                        VALUES (%s, %s, %s, NOW())
                        ON CONFLICT (device_id) DO UPDATE
                        SET online = %s, ultima_conexion = NOW()
                        """,
                        (device_id, f"Aula {aula_slug.upper()}", esta_online, esta_online)
                    )

                elif canal == "telemetria":
                    salud = data.get("salud") or {}
                    modo = str(data.get("modo", "CLASE")).upper()
                    ts = data.get("timestamp")

                    cur.execute(
                        """
                        INSERT INTO dispositivos (device_id, nombre_aula, modo_actual, online, ultima_conexion)
                        VALUES (%s, %s, %s, TRUE, NOW())
                        ON CONFLICT (device_id) DO UPDATE
                        SET modo_actual = %s, online = TRUE, ultima_conexion = NOW()
                        """,
                        (device_id, f"Aula {aula_slug.upper()}", modo, modo)
                    )

                    cur.execute(
                        """
                        INSERT INTO lecturas_telemetria (
                            device_id, timestamp, db_rms, db_max, zcr,
                            voz_activa, uptime_s, ram_libre, wifi_rssi
                        ) VALUES (%s, COALESCE(%s::timestamptz, NOW()), %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            device_id,
                            ts,
                            float(data.get("db_rms", 0.0)),
                            float(data.get("db_max", data.get("db_rms", 0.0))),
                            float(data.get("zcr", 0.0)),
                            bool(data.get("voz_activa", False)),
                            int(salud.get("uptime_s", 0)),
                            int(salud.get("ram_libre_bytes", 0)),
                            int(salud.get("wifi_rssi_dbm", -100)),
                        )
                    )

                elif canal == "eventos":
                    ts = data.get("timestamp")
                    cur.execute(
                        """
                        INSERT INTO dispositivos (device_id, nombre_aula, online, ultima_conexion)
                        VALUES (%s, %s, TRUE, NOW())
                        ON CONFLICT (device_id) DO UPDATE
                        SET online = TRUE, ultima_conexion = NOW()
                        """,
                        (device_id, f"Aula {aula_slug.upper()}")
                    )

                    cur.execute(
                        """
                        INSERT INTO eventos_alarma (
                            device_id, timestamp, tipo_evento, severidad,
                            db_registrado, modo_activo
                        ) VALUES (%s, COALESCE(%s::timestamptz, NOW()), %s, %s, %s, %s)
                        """,
                        (
                            device_id,
                            ts,
                            str(data.get("tipo_evento", "RUIDO_SOSTENIDO")),
                            str(data.get("severidad", "ALERTA")),
                            float(data.get("db_registrado", 0.0)),
                            str(data.get("modo_activo", "CLASE")),
                        )
                    )
            conn.commit()
    except Exception as e:
        print(f"[MQTT ERROR] {msg.topic}: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    mqtt_client.username_pw_set(MQTT_USER, MQTT_PASS)
    mqtt_client.on_connect = on_connect
    mqtt_client.on_message = on_message
    mqtt_client.connect(MQTT_BROKER, MQTT_PORT, 60)
    mqtt_client.loop_start()
    yield
    mqtt_client.loop_stop()
    mqtt_client.disconnect()


app = FastAPI(title="Sistema IoT Monitoreo Acústico UTP", lifespan=lifespan)


class LoginRequest(BaseModel):
    username: str
    password: str


class ConfigDispositivo(BaseModel):
    modo_actual: str
    umbral_ruido_db: float
    umbral_critico_db: float
    confirmar_alarma: bool = False


@app.post("/api/login")
def login(datos: LoginRequest):
    with obtener_conexion() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, password_hash, rol FROM usuarios WHERE username = %s", (datos.username,))
            usuario = cur.fetchone()

    if not usuario or not pwd_context.verify(datos.password, usuario["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario o contraseña incorrectos")

    expira = datetime.now(timezone.utc) + timedelta(hours=12)
    token = jwt.encode(
        {"sub": usuario["username"], "rol": usuario["rol"], "exp": expira},
        JWT_SECRET,
        algorithm=JWT_ALGORITHM
    )
    return {"access_token": token, "token_type": "bearer", "username": usuario["username"], "rol": usuario["rol"]}


@app.get("/api/dispositivos")
def listar_dispositivos(usuario: dict = Depends(verificar_token)):
    with obtener_conexion() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM dispositivos ORDER BY device_id")
            return cur.fetchall()


@app.get("/api/telemetria/{device_id}")
def obtener_telemetria(device_id: str, limite: int = 40, usuario: dict = Depends(verificar_token)):
    with obtener_conexion() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, timestamp, db_rms, db_max, zcr, voz_activa,
                       uptime_s, ram_libre, wifi_rssi
                FROM lecturas_telemetria
                WHERE device_id = %s
                ORDER BY timestamp DESC
                LIMIT %s
                """,
                (device_id, limite)
            )
            filas = cur.fetchall()
            filas.reverse()
            return filas


@app.get("/api/alarmas/{device_id}")
def obtener_alarmas(device_id: str, limite: int = 20, usuario: dict = Depends(verificar_token)):
    with obtener_conexion() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, timestamp, tipo_evento, severidad, db_registrado,
                       modo_activo, confirmada, confirmada_por
                FROM eventos_alarma
                WHERE device_id = %s
                ORDER BY timestamp DESC
                LIMIT %s
                """,
                (device_id, limite)
            )
            return cur.fetchall()


@app.post("/api/alarmas/{alarma_id}/confirmar")
def confirmar_alarma(alarma_id: int, usuario: dict = Depends(verificar_token)):
    with obtener_conexion() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE eventos_alarma
                SET confirmada = TRUE, confirmada_por = %s
                WHERE id = %s
                RETURNING id, device_id, confirmada, confirmada_por
                """,
                (usuario["sub"], alarma_id)
            )
            res = cur.fetchone()
            if not res:
                raise HTTPException(status_code=404, detail="Alarma no encontrada")

            cur.execute(
                "SELECT modo_actual, umbral_ruido_db, umbral_critico_db FROM dispositivos WHERE device_id = %s",
                (res["device_id"],)
            )
            disp = cur.fetchone()
            conn.commit()

    if disp:
        prefijo = RUTAS_DISPOSITIVOS.get(res["device_id"], "utp/aula132/acustica")
        topico = f"{prefijo}/comandos"
        payload = json.dumps({
            "accion": "CONFIGURAR",
            "modo": disp["modo_actual"],
            "umbral_ruido_db": float(disp["umbral_ruido_db"]),
            "umbral_critico_db": float(disp["umbral_critico_db"]),
            "confirmar_alarma": True
        })
        mqtt_client.publish(topico, payload, qos=1)

    return res


@app.get("/api/alarmas/{device_id}/csv")
def exportar_alarmas_csv(device_id: str, usuario: dict = Depends(verificar_token)):
    with obtener_conexion() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, device_id, timestamp, tipo_evento, severidad,
                       db_registrado, modo_activo, confirmada, confirmada_por
                FROM eventos_alarma
                WHERE device_id = %s
                ORDER BY timestamp DESC
                """,
                (device_id,)
            )
            filas = cur.fetchall()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "device_id", "timestamp", "tipo_evento", "severidad", "db_registrado", "modo_activo", "confirmada", "confirmada_por"])
    for f in filas:
        writer.writerow([f["id"], f["device_id"], f["timestamp"], f["tipo_evento"], f["severidad"], f["db_registrado"], f["modo_activo"], f["confirmada"], f["confirmada_por"] or ""])

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=alarmas_{device_id}.csv"}
    )


@app.post("/api/dispositivos/{device_id}/config")
def actualizar_configuracion(device_id: str, cfg: ConfigDispositivo, usuario: dict = Depends(verificar_token)):
    prefijo = RUTAS_DISPOSITIVOS.get(device_id, "utp/aula132/acustica")
    topico = f"{prefijo}/comandos"
    payload = json.dumps({
        "accion": "CONFIGURAR",
        "modo": cfg.modo_actual.upper(),
        "umbral_ruido_db": cfg.umbral_ruido_db,
        "umbral_critico_db": cfg.umbral_critico_db,
        "confirmar_alarma": cfg.confirmar_alarma
    })
    info = mqtt_client.publish(topico, payload, qos=1)
    if info.rc != mqtt.MQTT_ERR_SUCCESS:
        raise HTTPException(status_code=500, detail="Error enviando configuración por MQTT")

    with obtener_conexion() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE dispositivos
                SET modo_actual = %s, umbral_ruido_db = %s, umbral_critico_db = %s
                WHERE device_id = %s
                """,
                (cfg.modo_actual.upper(), cfg.umbral_ruido_db, cfg.umbral_critico_db, device_id)
            )
        conn.commit()
    return {"status": "actualizado", "topico": topico, "payload": json.loads(payload)}

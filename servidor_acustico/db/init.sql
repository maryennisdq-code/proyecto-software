CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS dispositivos (
    device_id VARCHAR(32) PRIMARY KEY,
    nombre_aula VARCHAR(64) NOT NULL,
    modo_actual VARCHAR(16) DEFAULT 'CLASE',
    umbral_ruido_db NUMERIC(5,2) DEFAULT 65.00,
    umbral_critico_db NUMERIC(5,2) DEFAULT 80.00,
    online BOOLEAN DEFAULT FALSE,
    ultima_conexion TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS lecturas_telemetria (
    id BIGSERIAL PRIMARY KEY,
    device_id VARCHAR(32) REFERENCES dispositivos(device_id) ON DELETE CASCADE,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    db_rms NUMERIC(5,2) NOT NULL,
    db_max NUMERIC(5,2) NOT NULL,
    zcr NUMERIC(5,4) NOT NULL,
    voz_activa BOOLEAN NOT NULL,
    uptime_s INTEGER NOT NULL,
    ram_libre INTEGER NOT NULL,
    wifi_rssi SMALLINT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lecturas_device_timestamp
    ON lecturas_telemetria (device_id, timestamp DESC);

CREATE TABLE IF NOT EXISTS eventos_alarma (
    id SERIAL PRIMARY KEY,
    device_id VARCHAR(32) REFERENCES dispositivos(device_id) ON DELETE CASCADE,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    tipo_evento VARCHAR(32) NOT NULL,
    severidad VARCHAR(16) NOT NULL,
    db_registrado NUMERIC(5,2) NOT NULL,
    modo_activo VARCHAR(16) NOT NULL,
    confirmada BOOLEAN DEFAULT FALSE,
    confirmada_por VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS usuarios (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    rol VARCHAR(20) NOT NULL DEFAULT 'OPERADOR',
    creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO dispositivos (device_id, nombre_aula, modo_actual, umbral_ruido_db, umbral_critico_db)
VALUES ('esp32_aula_01', 'Aula 132 - Edificio Sistemas', 'CLASE', 65.00, 80.00)
ON CONFLICT (device_id) DO NOTHING;

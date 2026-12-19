import os
import re
import sqlite3
import requests
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

PLACA_REGEX = re.compile(r"^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$")
DB_PATH = os.getenv("DB_PATH", "cache.db")

# Variáveis configuradas no painel do Render (Environment Variables)
PLATE_RECOGNIZER_TOKEN = os.getenv("PLATE_RECOGNIZER_TOKEN", "").strip()
API_PLACA_URL = os.getenv("API_PLACA_URL", "").strip()
API_PLACA_TOKEN = os.getenv("API_PLACA_TOKEN", "").strip()


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS veiculos (
                placa TEXT PRIMARY KEY,
                marca TEXT,
                modelo TEXT,
                ano TEXT,
                valor_fipe TEXT
            )
        """)


def normalizar_placa(texto: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(texto).upper())


def extrair_dados_api(data: dict) -> dict:
    marca = data.get("marca") or data.get("MARCA") or data.get("brand") or "-"
    modelo = data.get("modelo") or data.get("MODELO") or data.get("model") or "-"
    ano = (
        data.get("ano")
        or data.get("anoModelo")
        or data.get("ANO")
        or data.get("year")
        or "-"
    )

    valor_fipe = data.get("valor_fipe") or data.get("fipe_valor") or ""
    fipe = data.get("fipe")
    if not valor_fipe and isinstance(fipe, dict):
        dados_fipe = fipe.get("dados")
        if isinstance(dados_fipe, list) and dados_fipe:
            valor_fipe = dados_fipe[0].get("texto_valor") or dados_fipe[0].get("valor") or ""
        else:
            valor_fipe = fipe.get("texto_valor") or fipe.get("valor") or ""

    if not valor_fipe:
        valor_fipe = "Não informado pela API"

    return {
        "marca": str(marca),
        "modelo": str(modelo),
        "ano": str(ano),
        "valor_fipe": str(valor_fipe),
    }


init_db()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/ler-placa", methods=["POST"])
def ler_placa():
    foto = request.files.get("foto")
    if not foto:
        return jsonify({"erro": "Nenhuma imagem enviada"}), 400

    if not PLATE_RECOGNIZER_TOKEN:
        return jsonify({
            "erro": "Configure PLATE_RECOGNIZER_TOKEN no Render para leitura automática da foto."
        }), 503

    try:
        resp = requests.post(
            "https://api.platerecognizer.com/v1/plate-reader/",
            headers={"Authorization": f"Token {PLATE_RECOGNIZER_TOKEN}"},
            files={"upload": (foto.filename or "placa.jpg", foto.read(), foto.mimetype or "image/jpeg")},
            data={"regions": "br"},
            timeout=20,
        )
        resp.raise_for_status()
        payload = resp.json()
    except Exception as e:
        return jsonify({"erro": f"Falha ao ler imagem: {e}"}), 502

    resultados = payload.get("results") or []
    if not resultados:
        return jsonify({"erro": "Nenhuma placa detectada na foto. Tente mais perto e sem reflexo."}), 422

    placa = normalizar_placa(resultados[0].get("plate", ""))
    if not PLACA_REGEX.match(placa):
        return jsonify({"erro": f"Texto lido inválido ({placa}). Corrija manualmente."}), 422

    return jsonify({"placa": placa})


@app.route("/consultar/<placa>")
def consultar(placa):
    placa = normalizar_placa(placa)
    if not PLACA_REGEX.match(placa):
        return jsonify({"erro": "Formato de placa inválido"}), 400

    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT marca, modelo, ano, valor_fipe FROM veiculos WHERE placa = ?",
            (placa,),
        ).fetchone()

    if row and row[0] != "EXEMPLO":
        return jsonify({
            "placa": placa,
            "marca": row[0],
            "modelo": row[1],
            "ano": row[2],
            "valor_fipe": row[3],
            "origem": "cache",
        })

    if not API_PLACA_URL or not API_PLACA_TOKEN:
        return jsonify({
            "erro": "Configure API_PLACA_URL e API_PLACA_TOKEN nas Environment Variables do Render."
        }), 503

    url = API_PLACA_URL.replace("{placa}", placa).replace("{token}", API_PLACA_TOKEN)
    headers = {"Authorization": f"Bearer {API_PLACA_TOKEN}"} if "{token}" not in API_PLACA_URL else {}

    try:
        resp = requests.get(url, headers=headers, timeout=20)
        resp.raise_for_status()
        raw = resp.json()
    except Exception as e:
        return jsonify({"erro": f"Erro ao consultar API veicular: {e}"}), 502

    dados = extrair_dados_api(raw if isinstance(raw, dict) else {})

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO veiculos VALUES (?, ?, ?, ?, ?)",
            (placa, dados["marca"], dados["modelo"], dados["ano"], dados["valor_fipe"]),
        )

    return jsonify({"placa": placa, **dados, "origem": "api"})


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5020))
    app.run(host="0.0.0.0", port=port, debug=True)

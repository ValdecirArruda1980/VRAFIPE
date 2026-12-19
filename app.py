import os
import re
import sqlite3
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

PLACA_REGEX = re.compile(r"^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$")
DB_PATH = os.getenv("DB_PATH", "cache.db")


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
    return re.sub(r"[^A-Z0-9]", "", texto.upper())


init_db()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/ler-placa", methods=["POST"])
def ler_placa():
    foto = request.files.get("foto")
    if not foto:
        return jsonify({"erro": "Nenhuma imagem enviada"}), 400

    texto_lido = "ABC1D23"
    placa = normalizar_placa(texto_lido)

    if not PLACA_REGEX.match(placa):
        return jsonify({"erro": "Placa não identificada", "bruto": texto_lido}), 422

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

    if row:
        return jsonify({
            "placa": placa,
            "marca": row[0],
            "modelo": row[1],
            "ano": row[2],
            "valor_fipe": row[3],
            "origem": "cache",
        })

    dados = {
        "marca": "EXEMPLO",
        "modelo": "Configure sua API veicular no Render",
        "ano": "2020/2020",
        "valor_fipe": "R$ 0,00",
    }

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO veiculos VALUES (?, ?, ?, ?, ?)",
            (placa, dados["marca"], dados["modelo"], dados["ano"], dados["valor_fipe"]),
        )

    return jsonify({"placa": placa, **dados, "origem": "api"})


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5020))
    app.run(host="0.0.0.0", port=port, debug=True)

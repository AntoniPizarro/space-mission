"""Comprobación de arranque independiente; no es una API de la partida."""

from flask import Flask

import config

app = Flask(__name__)


@app.get("/")
def home():
    return "Proyecto FLASK"


if __name__ == "__main__":
    app.run(
        host=config.LOCAL_HOST, port=config.validate_port("API_PORT", config.API_PORT),
        debug=False, load_dotenv=False,
    )
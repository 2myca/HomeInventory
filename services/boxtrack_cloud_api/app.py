"""Isolated BoxTrack cloud service foundation; not an inventory API yet."""
from flask import Flask, jsonify


def create_app():
    """Only process liveness is exposed until real authorization exists."""
    app = Flask(__name__, static_folder=None)

    @app.get("/healthz")
    def health():
        return jsonify(status="ok")

    return app

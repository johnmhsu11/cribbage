"""
app.py - Flask server for the cribbage web UI.
Routes:
  GET  /           → index.html
  GET  /api/state  → current game state (JSON)
  POST /api/action → {action, data?} → updated game state (JSON)
"""

from flask import Flask, jsonify, request, render_template
from game_engine import GameEngine

app = Flask(__name__)

# Single global game instance (fine for local single-player use).
game = GameEngine()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/state", methods=["GET"])
def get_state():
    return jsonify(game.get_state())


@app.route("/api/action", methods=["POST"])
def action():
    body = request.get_json(silent=True)
    if not body or "action" not in body:
        return jsonify({"error": "Request body must include an 'action' field"}), 400

    action_name = body["action"]
    data = body.get("data", None)

    try:
        state = game.handle_action(action_name, data)
        return jsonify(state)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5000))
    print(f"Cribbage running at http://localhost:{port}")
    app.run(debug=True, port=port)

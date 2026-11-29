"""Small standard-library room server. Run with: python server.py"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import random
import secrets
import threading
import urllib.parse

from ai import LEVELS, choose_move, observation
from rules import Game
from training_data import make_record, save_game, stats as training_stats
from learning import learning_status, level6_status

ROOT = Path(__file__).resolve().parent
ROOMS: dict[str, dict] = {}
LOCK = threading.RLock()


def player_name(value, fallback: str) -> str:
    """Return a short display name without the old colour-name defaults."""
    if not isinstance(value, str):
        return fallback
    return value.strip()[:18] or fallback


def ai_action(game: Game, difficulty: int) -> dict:
    """Play one move and return its private-observation training sample."""
    player = game.turn
    if difficulty >= 3 and game.lead_card is None and game.talon_open and game.trump_card:
        trump_lower = next((c for c in game.hands[player] if c["suit"] == game.trump and c["rank"] == "Alo"), None)
        if trump_lower:
            game.exchange_trump(player)
    state = observation(game, player)
    card, declare = choose_move(game, difficulty)
    game.play(player, card["id"], declare)
    return {"observation": state, "action": {"card": card["id"], "declare": declare}}


def active_model_version() -> int | None:
    """Read model metadata only; browser requests never trigger training."""
    if 6 not in LEVELS:
        return None
    try:
        from learning import load_active_model
        model = load_active_model()
        return model.get("model_version") if model else None
    except OSError:
        return None


def _start_deal(room: dict) -> None:
    """Replace only the current deal, preserving the room's match score."""
    starter = random.randrange(2) if room["mode"] == "ai" else 0
    room["game"] = Game.new(starting_player=starter, names=room["names"][:])
    room["training_samples"] = []
    room["training_saved"] = False
    room["training_error"] = None
    room.pop("training_saved_count", None)
    if room["mode"] == "ai" and room["game"].turn == 1:
        room["training_samples"].append(ai_action(room["game"], room["difficulty"]))


def _save_finished_ai_deal(room: dict) -> None:
    """Archive exactly one human-vs-AI deal, whether or not it is a Bummerl."""
    game = room["game"]
    if room["mode"] != "ai" or not game.finished or room["training_saved"]:
        return
    try:
        room["training_saved_count"] = save_game(make_record(
            room["difficulty"], room["training_samples"], game.winner, game.points[:], game.end_reason,
            active_model_version() if room["difficulty"] == 6 else None))
        room["training_saved"] = True
        print(f"Tanulási parti mentve ({room['training_saved_count']}/{training_stats()['capacity']}): {training_stats()['format']}")
    except OSError as exc:
        room["training_error"] = str(exc)
        print(f"Nem sikerült a tanulási partit menteni: {exc}")


def _score_finished_deal(room: dict) -> None:
    """Score an ended deal once; safe to call from a polling-backed room."""
    game, match = room["game"], room["match"]
    if not game.finished or match["scored_current_deal"]:
        return
    result = game.deal_result()
    if result is None:
        return
    if match["enabled"]:
        match["scores"][result["winner"]] += result["game_points"]
        if match["scores"][result["winner"]] >= match["target"]:
            match["winner"] = result["winner"]
    match["last_result"] = result
    match["scored_current_deal"] = True
    _save_finished_ai_deal(room)


class Handler(BaseHTTPRequestHandler):
    server_version = "SnapszerDemo/1.0"

    def log_message(self, *_args):
        pass

    def _send(self, status: int, payload, content_type="application/json; charset=utf-8"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(size) or b"{}")
        except (ValueError, json.JSONDecodeError):
            raise ValueError("Hibás kérés.")

    def _room(self, code):
        room = ROOMS.get(code.upper())
        if room is None:
            raise KeyError("Nem található ilyen szoba.")
        return room

    def _player(self, room, token):
        if room["mode"] == "hotseat" and token == room["tokens"][0]:
            return room["game"].turn
        try:
            return room["tokens"].index(token)
        except ValueError:
            raise PermissionError("Érvénytelen játékoskulcs.")

    def _view(self, room, player):
        if room["mode"] == "hotseat":
            player = room["game"].turn
        names = room["names"][:]
        if room["mode"] == "online" and not room["tokens"][1]:
            names[1] = "Várakozás..."
        view = room["game"].view(player, "", room["code"], room["mode"], names)
        match = room["match"]
        view["match"] = {
            "enabled": match["enabled"], "target": match["target"], "scores": match["scores"][:],
            "deal_number": match["deal_number"], "winner": match["winner"],
            "last_result": match["last_result"], "can_next_deal": bool(room["game"].finished and (not match["enabled"] or match["winner"] is None)),
        }
        if room["mode"] == "ai":
            view["ai_difficulty"] = room["difficulty"]
            view["level6"] = level6_status()
            if room["game"].finished:
                view["training_archive"] = {
                    "saved": room["training_saved"],
                    "count": room.get("training_saved_count"),
                    "capacity": training_stats()["capacity"],
                    "error": room.get("training_error"),
                }
        return view

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/ai/stats":
            return self._send(200, {**training_stats(), **learning_status()})
        if parsed.path == "/":
            return self._send(200, (ROOT / "static" / "index.html").read_bytes(), "text/html; charset=utf-8")
        if parsed.path.startswith("/static/"):
            rel = parsed.path.removeprefix("/static/")
            if rel not in {"app.js", "style.css", "original-hungarian-tell-set.jpg"}:
                return self._send(404, {"error": "Nincs ilyen fájl."})
            p = ROOT / "static" / rel
            content_type = "image/jpeg" if rel.endswith(".jpg") else ("text/javascript; charset=utf-8" if rel.endswith(".js") else "text/css; charset=utf-8")
            return self._send(200, p.read_bytes(), content_type)
        parts = parsed.path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "rooms"]:
            try:
                query = urllib.parse.parse_qs(parsed.query)
                with LOCK:
                    room = self._room(parts[2])
                    player = self._player(room, query.get("token", [""])[0])
                    self._send(200, self._view(room, player))
            except KeyError as exc:
                self._send(404, {"error": str(exc)})
            except PermissionError as exc:
                self._send(403, {"error": str(exc)})
            return
        self._send(404, {"error": "Nincs ilyen oldal."})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        try:
            body = self._body()
            if parsed.path == "/api/rooms":
                mode = body.get("mode", "ai")
                if mode not in {"ai", "online", "hotseat"}:
                    raise ValueError("Ismeretlen játékmód.")
                difficulty = body.get("difficulty", 3)
                if type(difficulty) is not int or difficulty not in LEVELS:
                    raise ValueError("Válassz 1 és 5 közötti gépi nehézségi szintet.")
                with LOCK:
                    code = secrets.token_urlsafe(4).replace("-", "").replace("_", "").upper()[:6]
                    while code in ROOMS:
                        code = secrets.token_urlsafe(4).replace("-", "").replace("_", "").upper()[:6]
                    token = secrets.token_urlsafe(24)
                    names = [
                        player_name(body.get("name"), "Human"),
                        "Számítógép" if mode == "ai" else "Második játékos",
                    ]
                    tokens = [token, None]
                    if mode == "ai":
                        tokens[1] = "AI"
                    elif mode == "hotseat":
                        tokens[1] = token
                    match_enabled = body.get("match", True)
                    if type(match_enabled) is not bool:
                        raise ValueError("A játékhossz érvénytelen.")
                    room = {"code": code, "mode": mode, "tokens": tokens, "names": names,
                            "difficulty": difficulty, "training_samples": [], "training_saved": False, "training_error": None,
                            "match": {"enabled": match_enabled, "target": 7, "scores": [0, 0],
                                      "deal_number": 1, "winner": None, "last_result": None,
                                      "scored_current_deal": False}}
                    _start_deal(room)
                    ROOMS[code] = room
                return self._send(201, {"code": code, "token": token, "player": room["game"].turn if mode == "hotseat" else 0})
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 4 and parts[:2] == ["api", "rooms"] and parts[3] == "join":
                with LOCK:
                    room = self._room(parts[2])
                    if room["mode"] != "online":
                        raise ValueError("Ehhez a szobához nem lehet csatlakozni.")
                    if room["tokens"][1]:
                        raise ValueError("A szoba már megtelt.")
                    token = secrets.token_urlsafe(24)
                    room["tokens"][1] = token
                    room["names"][1] = player_name(body.get("name"), "Második játékos")
                    room["game"].names = room["names"][:]
                    return self._send(200, {"code": room["code"], "token": token, "player": 1})
            if len(parts) == 4 and parts[:2] == ["api", "rooms"] and parts[3] == "act":
                with LOCK:
                    room = self._room(parts[2])
                    player = self._player(room, body.get("token", ""))
                    game = room["game"]
                    recent_opponent_trick = None
                    if room["mode"] == "online" and room["tokens"][1] is None:
                        raise ValueError("Várjuk a másik játékost.")
                    action = body.get("action")
                    if action == "play":
                        game.play(player, body.get("card_id", ""), body.get("declare_suit"))
                        if game.last_trick_winner == 1 and len(game.last_trick or []) == 2:
                            recent_opponent_trick = game.last_trick[:]
                        if room["mode"] == "ai":
                            while not game.finished and game.turn == 1:
                                room["training_samples"].append(ai_action(game, room["difficulty"]))
                                if game.last_trick_winner == 1 and len(game.last_trick or []) == 2:
                                    recent_opponent_trick = game.last_trick[:]
                    elif action == "close":
                        game.close_talon(player)
                    elif action == "exchange":
                        game.exchange_trump(player)
                    else:
                        raise ValueError("Ismeretlen lépés.")
                    _score_finished_deal(room)
                    view = self._view(room, player)
                    if recent_opponent_trick:
                        view["recent_opponent_trick"] = recent_opponent_trick
                    return self._send(200, view)
            if len(parts) == 4 and parts[:2] == ["api", "rooms"] and parts[3] == "next-deal":
                with LOCK:
                    room = self._room(parts[2])
                    self._player(room, body.get("token", ""))
                    if not room["game"].finished:
                        raise ValueError("A következő leosztás csak a jelenlegi végén indítható.")
                    if room["match"]["enabled"] and room["match"]["winner"] is not None:
                        raise ValueError("A Bummerl már véget ért. Indíts új teljes partit.")
                    room["match"]["deal_number"] += 1
                    room["match"]["scored_current_deal"] = False
                    room["match"]["last_result"] = None
                    _start_deal(room)
                    player = self._player(room, body.get("token", ""))
                    return self._send(200, self._view(room, player))
        except KeyError as exc:
            return self._send(404, {"error": str(exc)})
        except PermissionError as exc:
            return self._send(403, {"error": str(exc)})
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})
        self._send(404, {"error": "Nincs ilyen útvonal."})


if __name__ == "__main__":
    host = "0.0.0.0"
    port = 8000
    print(f"Snapszer fut: http://localhost:{port}")
    print("Másik eszköz a helyi hálózaton: http://<a gép IP-címe>:8000")
    ThreadingHTTPServer((host, port), Handler).serve_forever()

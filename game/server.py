"""Serveur local : python server.py  puis ouvrir http://localhost:8000"""
import json
import os
import queue
import random
import re
import sys
import time
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import bluetooth
from link import Link
from view import (add_ais, ai_table, ai_turn, answer, automa_level, catalog, check_colors, new_game, player_colors,
                  replay, score_setting, state)

WEB = Path(__file__).parent / "web"
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
LOCK = threading.Lock()
GAME = None
META, HISTORY = {}, []
TABLE, SEAT = None, None  # joueurs IA ; dernier humain montré à l'écran
SAVES = Path.home() / "mars_saves"  # hors du dossier du jeu : survit aux mises à jour
PAGES = {"": "index.html", "bluetooth": "pc.html"}
FILES = {"index.html", "pc.html", "app.js", "mobile.js", "pc.js", "qrcode.js", "style.css", "pc.css"}
LINK = Link(bluetooth.Windows, SAVES / "bluetooth")  # parties avec des téléphones


def save_path(name):
    name = re.sub(r"[^\w \-]", "", str(name)).strip()[:40] or "partie"
    return SAVES / f"{name}.json"


def save_list():
    out = []
    for f in sorted(SAVES.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            out.append({"name": f.stem, "date": data["date"], "generation": data["generation"],
                        "players": data["meta"]["names"]})
        except (OSError, ValueError, KeyError):
            continue
    return out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body, kind="application/json", code=200):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    @staticmethod
    def screen():
        global SEAT
        ais = [i for i, level in enumerate(META.get("ais") or []) if level]
        turn = GAME.pending().player.index if GAME.pending() else GAME.active
        if turn not in ais:
            SEAT = turn
        elif SEAT is None or SEAT in ais or SEAT >= len(GAME.players):  # une IA joue : l'écran reste à un humain
            SEAT = next(i for i in range(len(GAME.players)) if i not in ais)
        return dict(state(GAME, SEAT if turn in ais else None), colors=player_colors(META), ai=ais, host=True,
                    tick=len(HISTORY), thinking=ai_turn(GAME, TABLE))

    def do_GET(self):
        if self.path == "/api/catalog":
            return self.send(catalog())
        if self.path == "/api/saves":
            return self.send(save_list())
        if self.path == "/api/state":
            with LOCK:
                return self.send(self.screen() if GAME else {"none": True})
        if self.path == "/events":
            return self.events()
        name = self.path.split("?")[0].lstrip("/")
        name = PAGES.get(name, name)
        if name in FILES:
            return self.send((WEB / name).read_bytes(), TYPES[Path(name).suffix])
        self.send({"error": "introuvable"}, code=404)

    def events(self):
        """Messages du Bluetooth vers la page, au fil de l'eau (EventSource)."""
        if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            return self.send({"error": "refusé"}, code=403)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        page = LINK.attach()
        try:
            while True:
                try:
                    text = "data: " + page.get(timeout=10)
                except queue.Empty:
                    text = ": toujours là"
                self.wfile.write((text + "\n\n").encode())
                self.wfile.flush()
        except OSError:
            LINK.detach(page)  # page fermée ou rechargée

    def do_POST(self):
        global GAME, META, HISTORY, TABLE, SEAT
        # refuse les requêtes venant d'un autre site ouvert dans le navigateur
        if self.headers.get("Content-Type") != "application/json":
            return self.send({"error": "format refusé"}, code=400)
        if self.path == "/pc":
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                LINK.call(body["call"], body.get("args", []))
                return self.send({"ok": True})
            except (ValueError, KeyError, TypeError) as e:
                return self.send({"error": str(e)}, code=400)
        with LOCK:
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if self.path == "/api/new":
                    names = [str(n)[:20] or f"Joueur {i + 1}" for i, n in enumerate(body["names"])][:5]
                    rows = list(zip(names, check_colors(body.get("colors"), len(names))))
                    levels = [None] * len(names) + add_ais(body, rows)
                    seats = [(n, c, x) for (n, c), x in zip(rows, levels)]
                    random.shuffle(seats)  # ordre du tour tiré au sort
                    META = {"seed": random.randrange(2 ** 31), "names": [n for n, _, _ in seats], "ais": [x for *_, x in seats],
                            "rules": 6,
                            "prelude": bool(body.get("prelude", True)), "draft": bool(body.get("draft")),
                            "colors": [c for _, c, _ in seats], "ext": body.get("ext") or {},
                            "automa": None if any(levels) else automa_level(body, names), "scores": score_setting(body.get("scores", True)),
                         "test": [i for i, level in enumerate(x for *_, x in seats) if not level] if body.get("test") else [],
                            "banned": [str(n) for n in body.get("banned", [])],
                            "map": str(body.get("map", "Tharsis")), "goals": body.get("goals", "map")}
                    GAME, HISTORY, TABLE, SEAT = new_game(META), [], ai_table(META), None
                elif self.path == "/api/load":
                    data = json.loads(save_path(body["name"]).read_text(encoding="utf-8"))
                    GAME = replay(data)
                    META, HISTORY = data["meta"], data["history"]
                    TABLE, SEAT = ai_table(META), None
                elif GAME is None:
                    raise ValueError("Aucune partie en cours")
                elif self.path == "/api/tick":  # l'écran a montré le dernier coup : l'IA suivante peut jouer
                    seat = ai_turn(GAME, TABLE)
                    if seat is not None and body.get("n") == len(HISTORY):
                        HISTORY.append(TABLE.move(GAME, HISTORY, seat))
                elif self.path == "/api/answer":
                    TABLE and TABLE.mark(GAME, HISTORY)
                    HISTORY += answer(GAME, body["picks"], body.get("then"))
                elif self.path == "/api/act":
                    TABLE and TABLE.mark(GAME, HISTORY)
                    GAME.act(body["action"])
                    HISTORY.append(["act", body["action"]])
                elif self.path == "/api/save":
                    SAVES.mkdir(parents=True, exist_ok=True)
                    path = save_path(body["name"])
                    path.write_text(json.dumps({"date": time.strftime("%d/%m/%Y %H:%M"),
                                                "generation": GAME.generation, "meta": META,
                                                "history": HISTORY}), encoding="utf-8")
                    return self.send({"saved": path.stem, "folder": str(SAVES)})
                else:
                    return self.send({"error": "introuvable"}, code=404)
                self.send(self.screen())
            except (ValueError, KeyError, TypeError, AttributeError, IndexError, OSError) as e:
                self.send({"error": str(e)}, code=400)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # sous Windows, deux jeux pourraient sinon prendre le même port


def open_server(port):
    """Prend le premier port libre à partir de port."""
    for p in range(port, port + 20):
        try:
            return Server(("127.0.0.1", p), Handler)
        except OSError:
            continue
    raise SystemExit("Aucun port libre : fermez les autres fenêtres du jeu.")


if __name__ == "__main__":
    ports = [int(a) for a in sys.argv[1:] if a.isdigit()]
    server = open_server(ports[0] if ports else 8000)
    url = f"http://localhost:{server.server_port}"
    print(f"Mars est ouvert dans le navigateur : {url}\nGardez cette fenêtre ouverte ; fermez-la pour quitter le jeu.", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    server.serve_forever()

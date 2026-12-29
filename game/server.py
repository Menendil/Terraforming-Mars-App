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
from view import answer, automa_level, catalog, check_colors, new_game, player_colors, replay, state

WEB = Path(__file__).parent / "web"
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
LOCK = threading.Lock()
GAME = None
META, HISTORY = {}, []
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
        return dict(state(GAME), colors=player_colors(META))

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
        global GAME, META, HISTORY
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
                    colors = check_colors(body.get("colors"), len(names))
                    seats = random.sample(list(zip(names, colors)), len(names))  # ordre du tour tiré au sort
                    META = {"seed": random.randrange(2 ** 31), "names": [n for n, _ in seats], "rules": 6,
                            "prelude": bool(body.get("prelude", True)), "draft": bool(body.get("draft")),
                            "colors": [c for _, c in seats], "ext": body.get("ext") or {},
                            "automa": automa_level(body, names), "scores": bool(body.get("scores", True)),
                            "banned": [str(n) for n in body.get("banned", [])],
                            "map": str(body.get("map", "Tharsis")), "goals": body.get("goals", "map")}
                    GAME, HISTORY = new_game(META), []
                elif self.path == "/api/load":
                    data = json.loads(save_path(body["name"]).read_text(encoding="utf-8"))
                    GAME = replay(data)
                    META, HISTORY = data["meta"], data["history"]
                elif GAME is None:
                    raise ValueError("Aucune partie en cours")
                elif self.path == "/api/answer":
                    HISTORY += answer(GAME, body["picks"], body.get("then"))
                elif self.path == "/api/act":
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

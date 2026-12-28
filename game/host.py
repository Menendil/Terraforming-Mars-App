"""La partie vue depuis le téléphone hôte : salon, joueurs, sauvegardes.

L'application Android ne fait que transporter des lignes JSON (Bluetooth) ; tout est décidé ici.
Chaque fonction renvoie une liste de [connexion, message]. La connexion de l'hôte est "local".
"""
import json
import random
import re
import time
from pathlib import Path

import engine
from view import catalog, new_game, replay, state

LOCAL = "local"
MAX_PLAYERS = 5


class Host:
    def __init__(self, saves_dir):
        self.saves = Path(saves_dir)
        self.members = {}  # connexion -> {id, name}, dans l'ordre d'arrivée
        self.seats = []    # pendant la partie : {id, name, moves}
        self.game, self.meta, self.history = None, {}, []
        self.out = []

    # ---------------------------------------------------------------- envoi
    def send(self, conn, kind, **data):
        self.out.append([conn, json.dumps(dict(data, type=kind), ensure_ascii=False)])

    def seat_of(self, conn):
        member = self.members.get(conn)
        return next((i for i, s in enumerate(self.seats) if member and s["id"] == member["id"]), None)

    def lobby(self):
        names = [m["name"] for m in self.members.values()]
        for i, conn in enumerate(self.members):
            self.send(conn, "lobby", players=names, you=i, host=conn == LOCAL)

    def broadcast(self):
        online = {m["id"] for m in self.members.values()}
        offline = [s["name"] for s in self.seats if s["id"] not in online]
        pending = [d.player.name for d in self.game.queue if isinstance(d, engine.Decision)]
        for conn in self.members:
            seat = self.seat_of(conn)
            if seat is None:
                continue
            data = state(self.game, seat)
            data.update(move=self.seats[seat]["moves"], host=conn == LOCAL, offline=offline,
                        waiting=list(dict.fromkeys(pending)))
            self.send(conn, "state", data=data)

    # ---------------------------------------------------------------- réception
    def receive(self, conn, line):
        self.out = []
        try:
            msg = json.loads(line)
            if msg["type"] == "hello":
                self.hello(conn, msg)
            elif conn in self.members:
                self.request(conn, msg["path"], msg.get("body") or {})
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, AssertionError,
                StopIteration) as e:
            self.send(conn, "error", error=str(e))
            if self.game:  # repartir d'un état sûr
                self.game = replay({"meta": self.meta, "history": self.history})
                self.broadcast()
        return self.out

    def disconnect(self, conn):
        self.out = []
        if self.members.pop(conn, None):
            if self.game:
                self.broadcast()
            else:
                self.lobby()
        return self.out

    def hello(self, conn, msg):
        uid = str(msg["id"])[:64]
        name = str(msg.get("name", "")).strip()[:20] or "Joueur"
        for other, m in list(self.members.items()):  # reconnexion du même téléphone
            if m["id"] == uid and other != conn:
                del self.members[other]
        if self.game:
            seat = next((s for s in self.seats if s["id"] == uid), None)
            if seat is None:  # autre téléphone : reprendre une place libre du même nom
                online = {m["id"] for m in self.members.values()}
                seat = next((s for s in self.seats if s["id"] not in online
                             and s["name"].lower() == name.lower()), None)
                if seat is None:
                    return self.send(conn, "error", error="Partie en cours : entrez le nom d'un joueur absent ("
                                     + ", ".join(s["name"] for s in self.seats if s["id"] not in online) + ")")
                seat["id"] = uid
            self.members[conn] = {"id": uid, "name": seat["name"]}
            return self.broadcast()
        if conn not in self.members and len(self.members) >= MAX_PLAYERS:
            return self.send(conn, "error", error=f"La partie est complète ({MAX_PLAYERS} joueurs)")
        taken = {m["name"].lower() for c, m in self.members.items() if c != conn}
        base, n = name, 2
        while name.lower() in taken:
            name, n = f"{base[:18]} {n}", n + 1
        self.members[conn] = {"id": uid, "name": name}
        self.lobby()

    def request(self, conn, path, body):
        if path in ("new", "load", "save", "saves", "quit", "catalog") and conn != LOCAL:
            raise ValueError("Réservé au téléphone hôte")
        if path == "catalog":
            self.send(conn, "catalog", **catalog())
        elif path == "new":
            names = [m["name"] for m in self.members.values()]
            self.meta = {"seed": random.randrange(2 ** 31), "names": names, "parallel": True,
                         "prelude": bool(body.get("prelude", True)),
                         "draft": bool(body.get("draft")) and len(names) > 1,
                         "banned": [str(n) for n in body.get("banned", [])],
                         "map": str(body.get("map", "Tharsis")), "goals": body.get("goals", "map")}
            self.game, self.history = new_game(self.meta), []
            self.seats = [{"id": m["id"], "name": m["name"], "moves": 0} for m in self.members.values()]
            self.broadcast()
        elif path == "saves":
            self.send(conn, "saves", saves=self.save_list())
        elif path == "load":
            self.load(body["name"])
        elif path == "quit":
            self.game, self.seats = None, []
            for c in self.members:
                self.send(c, "quit")
            self.lobby()
        elif self.game is None:
            raise ValueError("Aucune partie en cours")
        elif path == "save":
            self.save(body["name"])
        elif path in ("answer", "act"):
            seat = self.seat_of(conn)
            if seat is None or body.get("move") != self.seats[seat]["moves"]:
                return self.broadcast()  # double appui ou écran en retard : on rafraîchit
            if path == "answer":
                self.game.answer(body["picks"], seat)
                self.history.append(["answer", [body["picks"], seat]])
            else:
                if seat != self.game.active:
                    raise ValueError("Ce n'est pas votre tour")
                self.game.act(body["action"])
                self.history.append(["act", body["action"]])
            self.seats[seat]["moves"] += 1
            self.broadcast()
        else:
            raise ValueError("Demande inconnue")

    # ---------------------------------------------------------------- sauvegardes
    def save_path(self, name):
        name = re.sub(r"[^\w \-]", "", str(name)).strip()[:40] or "partie"
        return self.saves / f"{name}.json"

    def save(self, name):
        self.saves.mkdir(parents=True, exist_ok=True)
        path = self.save_path(name)
        path.write_text(json.dumps({"date": time.strftime("%d/%m/%Y %H:%M"), "generation": self.game.generation,
                                    "meta": self.meta, "history": self.history}), encoding="utf-8")
        self.send(LOCAL, "saved", name=path.stem)

    def save_list(self):
        out = []
        for f in sorted(self.saves.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                out.append({"name": f.stem, "date": data["date"], "generation": data["generation"],
                            "players": data["meta"]["names"]})
            except (OSError, ValueError, KeyError):
                continue
        return out

    def load(self, name):
        data = json.loads(self.save_path(name).read_text(encoding="utf-8"))
        names = data["meta"]["names"]
        if len(names) != len(self.members):
            raise ValueError(f"Il faut {len(names)} joueurs connectés : {', '.join(names)}")
        game = replay(data)
        free = list(self.members.values())
        seats = []
        for n in names:  # d'abord par nom, puis par ordre d'arrivée
            m = next((m for m in free if m["name"].lower() == n.lower()), None)
            if m:
                free.remove(m)
            seats.append(m)
        seats = [m or free.pop(0) for m in seats]
        self.game, self.meta, self.history = game, data["meta"], data["history"]
        self.seats = [{"id": m["id"], "name": n, "moves": 0} for m, n in zip(seats, names)]
        self.broadcast()


# ------------------------------------------------------------ appelé par Java
HOST = None


def setup(data_dir, saves_dir):
    global HOST
    engine.DATA = Path(data_dir)
    HOST = Host(saves_dir)


def receive(conn, line):
    return json.dumps(HOST.receive(conn, line))


def disconnect(conn):
    return json.dumps(HOST.disconnect(conn))

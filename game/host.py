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
from view import (PALETTE, add_ais, ai_table, ai_turn, answer, automa_level, catalog, check_colors, new_game,
                  player_colors, replay, score_setting, state)

LOCAL = "local"
AI = "ia"  # identifiant de place des joueurs IA
MAX_PLAYERS = 5


class Host:
    def __init__(self, saves_dir):
        self.saves = Path(saves_dir)
        # connexion -> {id, names, colors, seat}, dans l'ordre d'arrivée. Mode hybride : plusieurs noms sur un téléphone.
        self.members = {}  # seat : la place affichée en ce moment sur ce téléphone
        self.seats = []    # pendant la partie : {id, name, moves}
        self.game, self.meta, self.history = None, {}, []
        self.table = None  # les joueurs IA
        self.out = []

    # ---------------------------------------------------------------- envoi
    def send(self, conn, kind, **data):
        self.out.append([conn, json.dumps(dict(data, type=kind), ensure_ascii=False)])

    def seats_of(self, conn):
        member = self.members.get(conn)
        return [i for i, s in enumerate(self.seats) if member and s["id"] == member["id"]]

    def must_play(self, seat):
        g = self.game
        return not g.over and (g.pending_for(seat) is not None
                               or (not g.queue and g.stage == "actions" and g.active == seat))

    def shown_seat(self, conn):
        """La place à afficher : on ne change de joueur que si un autre, sur ce téléphone, doit jouer."""
        mine, member = self.seats_of(conn), self.members[conn]
        if not mine:
            return None
        if member.get("seat") not in mine:
            member["seat"] = mine[0]
        if not self.must_play(member["seat"]):
            member["seat"] = next((i for i in mine if self.must_play(i)), member["seat"])
        return member["seat"]

    def all_names(self):
        return [n for m in self.members.values() for n in m["names"]]

    def all_colors(self):
        return [c for m in self.members.values() for c in m["colors"]]

    def lobby(self):
        first = 0
        for conn, m in self.members.items():
            self.send(conn, "lobby", players=self.all_names(), colors=self.all_colors(), host=conn == LOCAL,
                      mine=list(range(first, first + len(m["names"]))),
                      phones=[len(x["names"]) for x in self.members.values()])
            first += len(m["names"])

    def broadcast(self):
        for conn in self.members:
            self.show(conn, self.shown_seat(conn))

    def show(self, conn, seat):
        if seat is None:
            return
        online = {m["id"] for m in self.members.values()}
        offline = [s["name"] for s in self.seats if s["id"] not in online and s["id"] != AI]
        pending = [d.player.name for d in self.game.queue if isinstance(d, engine.Decision)]
        data = state(self.game, seat)
        data.update(move=self.seats[seat]["moves"], host=conn == LOCAL, offline=offline,
                    waiting=list(dict.fromkeys(pending)), mine=self.seats_of(conn),
                    colors=player_colors(self.meta), tick=len(self.history),
                    ai=[i for i, s in enumerate(self.seats) if s["id"] == AI], thinking=ai_turn(self.game, self.table))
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
            seat = next((s for s in self.seats if s["id"] == uid and uid != AI), None)
            if seat is None:  # autre téléphone : reprendre une place libre du même nom
                online = {m["id"] for m in self.members.values()} | {AI}
                seat = next((s for s in self.seats if s["id"] not in online
                             and s["name"].lower() == name.lower()), None)
                if seat is None:
                    return self.send(conn, "error", error="Partie en cours : entrez le nom d'un joueur absent ("
                                     + ", ".join(s["name"] for s in self.seats if s["id"] not in online) + ")")
                lost = seat["id"]
                for s in self.seats:  # mode hybride : le nouveau téléphone reprend tous ceux de l'ancien
                    if s["id"] == lost:
                        s["id"] = uid
            colors = check_colors(self.meta.get("colors"), len(self.seats))
            mine = [i for i, s in enumerate(self.seats) if s["id"] == uid]
            self.members[conn] = {"id": uid, "names": [self.seats[i]["name"] for i in mine],
                                  "colors": [colors[i] for i in mine]}
            return self.broadcast()
        self.members.setdefault(conn, {"names": [], "colors": []})["id"] = uid
        try:
            self.set_names(conn, [name] + self.members[conn]["names"][1:])
        except ValueError:
            if not self.members[conn]["names"]:
                del self.members[conn]
            raise
        self.lobby()

    def set_names(self, conn, names):
        """Les joueurs d'un téléphone (plusieurs en mode hybride), sans doublon dans la partie."""
        others = [n for c, m in self.members.items() if c != conn for n in m["names"]]
        if len(others) + len(names) > MAX_PLAYERS:
            raise ValueError(f"La partie est complète ({MAX_PLAYERS} joueurs)")
        out = []
        for raw in names:
            base = name = str(raw).strip()[:20] or "Joueur"
            n = 2
            while name.lower() in {x.lower() for x in others + out}:
                name, n = f"{base[:18]} {n}", n + 1
            out.append(name)
        member = self.members[conn]
        kept = dict(zip(member["names"], member["colors"]))  # chacun garde la couleur qu'il a choisie
        member["names"], member["colors"] = out, [kept.get(n) for n in out]
        for i, c in enumerate(member["colors"]):
            if c is None:
                member["colors"][i] = next(k for k in range(PALETTE) if k not in self.all_colors())

    def request(self, conn, path, body):
        if path in ("new", "load", "save", "saves", "quit", "catalog", "tick") and conn != LOCAL:
            raise ValueError("Réservé au téléphone hôte")
        if path == "catalog":
            self.send(conn, "catalog", **catalog())
        elif path == "locals":
            if self.game:
                raise ValueError("Impossible d'ajouter un joueur pendant la partie")
            names = body["names"]
            if not isinstance(names, list) or not names:
                raise ValueError("Il faut au moins un joueur")
            self.set_names(conn, names)
            self.lobby()
        elif path == "color":
            index, color = body["index"], body["color"]
            colors = self.members[conn]["colors"]
            if self.game or type(index) is not int or not 0 <= index < len(colors):
                raise ValueError("Impossible de changer cette couleur")
            if color != colors[index]:
                if type(color) is not int or not 0 <= color < PALETTE or color in self.all_colors():
                    raise ValueError("Cette couleur est déjà prise")
                colors[index] = color
            self.lobby()
        elif path == "new":
            names = self.all_names()
            seats = [(m["id"], n, c) for m in self.members.values() for n, c in zip(m["names"], m["colors"])]
            rows = [(n, c) for _, n, c in seats]
            levels = add_ais(body, rows)
            seats = [(i, n, c, None) for i, n, c in seats]
            seats += [(AI, n, c, level) for (n, c), level in zip(rows[len(seats):], levels)]
            random.shuffle(seats)  # l'ordre du tour est tiré au sort : l'hôte n'est pas toujours premier
            self.meta = {"seed": random.randrange(2 ** 31), "names": [n for _, n, _, _ in seats], "parallel": True,
                         "ais": [x for *_, x in seats], "colors": [c for _, _, c, _ in seats], "rules": 7, "ext": body.get("ext") or {},
                         "automa": None if levels else automa_level(body, names), "scores": score_setting(body.get("scores", True)),
                         "test": [i for i, level in enumerate(x for *_, x in seats) if not level] if body.get("test") else [],
                         "prelude": bool(body.get("prelude", True)),
                         "draft": bool(body.get("draft")) and len(seats) > 1,
                         "banned": [str(n) for n in body.get("banned", [])],
                         "map": str(body.get("map", "Tharsis")), "goals": body.get("goals", "map")}
            self.game, self.history = new_game(self.meta), []
            self.seats = [{"id": i, "name": n, "moves": 0} for i, n, _, _ in seats]
            self.table = ai_table(self.meta)
            self.broadcast()
        elif path == "saves":
            self.send(conn, "saves", saves=self.save_list())
        elif path == "load":
            self.load(body["name"])
        elif path == "quit":
            self.game, self.seats, self.table = None, [], None
            for c in self.members:
                self.send(c, "quit")
            self.lobby()
        elif self.game is None:
            raise ValueError("Aucune partie en cours")
        elif path == "save":
            self.save(body["name"])
        elif path == "view":  # mode hybride : regarder la main d'un autre joueur de ce téléphone
            if body["seat"] not in self.seats_of(conn):
                raise ValueError("Ce joueur n'est pas sur ce téléphone")
            self.members[conn]["seat"] = body["seat"]
            self.show(conn, body["seat"])
        elif path == "tick":  # l'écran de l'hôte a montré le dernier coup : l'IA suivante peut jouer
            seat = ai_turn(self.game, self.table)
            if seat is not None and body.get("n") == len(self.history):
                self.history.append(self.table.move(self.game, self.history, seat))
                self.broadcast()
        elif path in ("answer", "act"):
            seat = body.get("seat")
            if seat not in self.seats_of(conn) or body.get("move") != self.seats[seat]["moves"]:
                return self.broadcast()  # double appui ou écran en retard : on rafraîchit
            if self.table:
                self.table.mark(self.game, self.history)
            if path == "answer":
                self.history += answer(self.game, body["picks"], body.get("then"), seat)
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
        ais = data["meta"].get("ais") or [None] * len(data["meta"]["names"])
        names = [n for n, level in zip(data["meta"]["names"], ais) if not level]
        free = [(m["id"], n) for m in self.members.values() for n in m["names"]]
        if len(names) != len(free):
            raise ValueError(f"Il faut {len(names)} joueurs dans le salon : {', '.join(names)}")
        game = replay(data)
        seats = []
        for n in names:  # d'abord par nom, puis par ordre d'arrivée
            m = next((m for m in free if m[1].lower() == n.lower()), None)
            if m:
                free.remove(m)
            seats.append(m)
        seats = [m or free.pop(0) for m in seats]
        self.game, self.meta, self.history = game, data["meta"], data["history"]
        humans = iter(seats)
        self.seats = [{"id": AI if level else next(humans)[0], "name": n, "moves": 0}
                      for n, level in zip(self.meta["names"], ais)]
        self.table = ai_table(self.meta)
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

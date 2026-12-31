"""Sauvegardes : automatique, export, import, suppression, passage du téléphone au PC : python test_saves.py"""
import json
import random
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

import server
from host import Host, library
import engine
from saves import Saves


class Phone:
    """L'hôte et ses invités, joués au hasard."""

    def __init__(self, folder, names):
        self.host, self.screens, self.last = Host(folder), {}, {}
        self.conns = ["local"] + [f"g{i}" for i in range(1, len(names))]
        for c, n in zip(self.conns, names):
            self.say(c, type="hello", id="id" + n, name=n)

    def say(self, conn, **msg):
        for to, line in self.host.receive(conn, json.dumps(msg)):
            m = json.loads(line)
            assert m["type"] != "error", m
            self.last[m["type"]] = m
            if m["type"] == "state":
                self.screens[to] = m["data"]

    def req(self, path, **body):
        self.say("local", type="req", path=path, body=body)

    def step(self, rng):
        s = self.screens["local"]
        if s["thinking"] is not None:
            return self.req("tick", n=s["tick"])
        c = rng.choice([c for c in self.conns if self.screens[c]["decision"] or self.screens[c]["actions"]])
        s = self.screens[c]
        path, body = move(s, rng)
        self.say(c, type="req", path=path, body=dict(body, move=s["move"], seat=s["viewer"]))


def move(s, rng):
    def pick(x):
        return rng.sample(range(len(x["options"])), rng.randint(x["min"], x["max"]))
    d = s["decision"]
    if d:
        return "answer", {"picks": pick(d)}
    action = rng.choice(s["actions"])  # certains champs ne servent qu'à l'écran
    return "act", {"action": {k: v for k, v in action.items() if k not in ("auto", "usable", "rates", "ways", "heat")}}


def facts(g):
    return json.dumps([g.generation, g.temperature, g.oxygen, g.oceans, [[p.name, p.tr, p.res, p.prod, [c["name"] for c in p.hand + p.played]]
                                                                        for p in g.players]])


def automatic(root):
    folder, rng = root / "phone", random.Random(3)
    phone = Phone(folder, ["Ada", "Tom"])
    phone.req("new", draft=True)
    store, seen = Saves(folder), {}
    assert store.list() == [] and phone.screens["local"]["autosave"] is None
    while not phone.host.game.over:
        before = phone.host.game.generation
        phone.step(rng)
        g = phone.host.game
        if g.generation != before or g.over:
            [one] = store.list()  # un seul fichier par partie, remplacé à chaque génération
            assert one["auto"] and one["generation"] == g.generation and one["over"] == g.over
            assert facts(server.replay(store.read(one["name"]))) == facts(g)
            shown = phone.screens["local"]["autosave"]
            assert shown["generation"] == g.generation and phone.screens["g1"]["autosave"] is None
            seen[g.generation] = 1
            if g.generation == 4 and not g.over:
                phone.req("save", name="Milieu")
                phone.host.saves.path("Milieu").rename(root / "milieu.json")
    assert len(seen) == phone.host.game.generation - 1
    auto = store.list()[0]
    # Reprendre une vieille sauvegarde manuelle n'efface pas la suite déjà jouée
    (root / "milieu.json").rename(folder / "Milieu.json")
    end = store.path(auto["name"]).read_text()
    phone.req("load", name="Milieu")
    while phone.host.game.generation == 4:
        phone.step(rng)
    assert store.path(auto["name"]).read_text() == end and len([s for s in store.list() if s["auto"]]) == 2
    # Reprendre une sauvegarde automatique continue la même
    newest = next(s["name"] for s in store.list() if s["auto"])
    phone.req("load", name=newest)
    now = phone.host.game.generation
    while phone.host.game.generation == now:
        phone.step(rng)
    assert len(store.list()) == 3 and next(s for s in store.list() if s["name"] == newest)["generation"] == now + 1
    # Un disque plein ne gêne pas la partie
    phone.host.saves.write = lambda *a, **k: (_ for _ in ()).throw(OSError("plein"))
    now = phone.host.game.generation
    while phone.host.game.generation == now and not phone.host.game.over:
        phone.step(rng)
    assert phone.screens["local"]["autosave"] == {"failed": True}
    return folder, newest


def window(root, folder, name):
    ask = lambda **m: json.loads(library(str(engine.DATA), str(folder), json.dumps(m)))
    out = ask(op="export", name=name)["file"]
    assert out["name"] == name + ".json"
    before = facts(server.replay(json.loads(out["text"])))
    got = ask(op="import", name="x.json", text=out["text"])  # même nom : rien n'est écrasé
    assert len(got["saves"]) == 4 and name + " - 2" in got["note"]
    assert facts(server.replay(Saves(folder).read(name + " - 2"))) == before
    assert not next(s for s in got["saves"] if s["name"] == name + " - 2")["auto"]
    got = ask(op="delete", name=name + " - 2")
    assert len(got["saves"]) == 3 and "error" not in got
    assert "error" in ask(op="delete", name=name + " - 2") and "error" in ask(op="boum")
    (root / "secret.json").write_text("{}")
    ask(op="delete", name="../secret")
    assert (root / "secret.json").exists()
    # Fichiers abîmés, étrangers ou trop récents : refusés, sans rien ajouter
    good = json.loads(out["text"])
    bad = ["", "pas du json", "[]", "{}", "null", json.dumps(dict(good, history=[["act", {"type": "triche"}]])), json.dumps(dict(good, history=5)),
           json.dumps(dict(good, meta=dict(good["meta"], names=["<b>"] * 9))), json.dumps(dict(good, meta=dict(good["meta"], colors=["red;}"]))),
           json.dumps(dict(good, meta=dict(good["meta"], rules=99))), "[" * 100000, "x" * 5_000_001,
           json.dumps(dict(good, history=good["history"] + [["answer", [99]]]))]
    for text in bad:
        got = ask(op="import", name="faux.json", text=text)
        assert "error" in got and len(got["saves"]) == 3, text[:60]


def between_devices(root):
    """Une partie commencée sur téléphone continue sur le PC, puis revient."""
    server.LIBRARY = Saves(root / "pc")
    web = server.open_server(8300)
    threading.Thread(target=web.serve_forever, daemon=True).start()

    def call(path, **body):
        r = urllib.request.Request(f"http://127.0.0.1:{web.server_port}/api/{path}", json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            return json.loads(urllib.request.urlopen(r).read())
        except urllib.error.HTTPError as e:
            raise AssertionError(json.loads(e.read())) from None

    def play_pc(s, rng, turns):
        for _ in range(turns):
            if s["over"]:
                break
            if s["thinking"] is not None:
                s = call("tick", n=s["tick"])
            else:
                path, body = move(s, rng)
                s = call(path, **body)
        return s
    for seed in range(6):
        rng = random.Random(seed)
        names = ["Ada", "Tom", "Zoé"][:2 + seed % 2]
        phone = Phone(root / f"p{seed}", names)
        phone.req("new", draft=seed % 2 == 0, ext={"venus": "both", "colonies": "both"} if seed % 3 == 0 else {},
                  **({"ai": {"count": 1, "level": "easy"}} if seed == 4 else {}))
        for _ in range((3, 60, 150)[seed % 3]):  # parfois pendant les choix simultanés du début
            phone.step(rng)
        phone.req("save", name=f"Partie {seed}")
        text = json.dumps(phone.host.saves.export(f"Partie {seed}"))
        assert "error" not in call("library", op="import", name="", text=text)
        s = call("load", name=f"Partie {seed}")
        assert facts(server.GAME) == facts(phone.host.game)
        play_pc(s, rng, 120)
        call("save", name=f"Retour {seed}")
        text = call("library", op="export", name=f"Retour {seed}")["file"]["text"]
        phone.host.saves.take("", text)
        phone.req("load", name=f"Retour {seed}")
        assert facts(server.GAME) == facts(phone.host.game)
        for _ in range(60):
            if phone.host.game.over:
                break
            phone.step(rng)
        phone.req("save", name="Fin")
        assert facts(server.replay(phone.host.saves.read("Fin"))) == facts(phone.host.game)
    # Une partie née sur le PC passe aussi sur un téléphone
    s = call("new", names=["Ada", "Tom"], draft=True)
    play_pc(s, random.Random(1), 400)
    assert [x for x in call("library", op="list")["saves"] if x["auto"]]
    phone = Phone(root / "last", ["Ada", "Tom"])
    call("save", name="PC")
    phone.host.saves.take("", json.dumps(server.LIBRARY.export("PC")))
    phone.req("load", name="PC")
    for _ in range(100):
        if not phone.host.game.over:
            phone.step(random.Random(_))
    phone.req("save", name="Fin")
    assert facts(server.replay(phone.host.saves.read("Fin"))) == facts(phone.host.game)
    web.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        window(tmp, *automatic(tmp))
        between_devices(tmp)
    print("Sauvegardes vérifiées (automatique, export, import, suppression, téléphone et PC)")

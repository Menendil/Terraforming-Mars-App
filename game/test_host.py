"""Parties complètes à travers le protocole des téléphones : python test_host.py"""
import json
import random
import sys
import tempfile

from host import Host
from test import EXTENSIONS


def run(seed, phones, saves):
    """phones : nombre de joueurs sur chaque téléphone ([1, 2] = mode hybride, 3 joueurs sur 2 téléphones)."""
    rng = random.Random(seed)
    host = Host(saves)
    conns = ["local"] + [f"c{i}" for i in range(1, len(phones))]
    screens, errors = {}, []

    def deliver(out, wanted=False):
        for conn, line in out:
            msg = json.loads(line)
            if msg["type"] == "error":
                assert wanted, msg
                errors.append(msg)
            if msg["type"] == "state":
                screens[conn] = msg["data"]

    def say(conn, wanted=False, **msg):
        deliver(host.receive(conn, json.dumps(msg)), wanted)

    for i, (c, n) in enumerate(zip(conns, phones)):
        say(c, type="hello", id=f"id{i}", name=f"P{i}")
        if n > 1:
            say(c, type="req", path="locals", body={"names": [f"P{i}"] + [f"P{i}-{k}" for k in range(1, n)]})
    say("local", type="req", path="color", body={"index": 0, "color": 7})
    if len(conns) > 1:  # couleur déjà prise
        say("c1", True, type="req", path="color", body={"index": 0, "color": 7})
    say("local", type="req", path="new", body={"draft": seed % 2 == 0, "prelude": seed % 5 != 0,
                                                "ext": EXTENSIONS[seed % 7]})
    owner = [conns[int(s["id"][2:])] for s in host.seats]  # place -> téléphone, dans l'ordre tiré au sort
    colors = screens["local"]["colors"]
    assert host.seats[colors.index(7)]["name"] == "P0" and len(set(colors)) == len(owner) == sum(phones)
    checked = together = False
    for step in range(20000):
        for c in conns:  # chacun ne voit que ses propres mains, et le bon joueur est affiché
            s = screens[c]
            me = s["viewer"]
            assert owner[me] == c and s["mine"] == [i for i, o in enumerate(owner) if o == c]
            assert [x["name"] for x in s["hand"]] == [x["name"] for x in host.game.players[me].hand]
            assert bool(s["decision"] or s["actions"]) == any(host.must_play(i) for i in s["mine"])
        if host.game.over:
            stats = screens["local"]["stats"]
            assert [x["label"] for x in stats] == ["Départ"] + [str(g + 1) for g in range(host.game.generation)] + ["Fin"]
            assert [x["score"] for x in stats[-1]["players"]] == [x["score"] for x in screens["local"]["players"]]
            return together
        ready = [c for c in conns if screens[c]["decision"] or screens[c]["actions"]]
        assert ready, "personne ne peut jouer"
        conn = rng.choice(ready)
        s = screens[conn]
        d, where = s["decision"], {"move": s["move"], "seat": s["viewer"]}
        if len(conns) > 1 and step == 5:  # on ne joue pas à la place d'un autre téléphone
            before = len(host.history)
            stranger = next(c for c in conns if c != conn)
            say(stranger, type="req", path="answer", body=dict(where, picks=[0]))
            say(stranger, True, type="req", path="view", body={"seat": s["viewer"]})
            assert len(host.history) == before and errors
            s = screens[conn]
            d = s["decision"]
        if d:
            def pick(x):
                return rng.sample(range(len(x["options"])), rng.randint(x["min"], x["max"]))
            body = dict(where, picks=pick(d))
            if d["then"] and rng.random() < .8:
                if not together:  # préludes invalides : rien ne doit être enregistré
                    before = len(host.history)
                    say(conn, True, type="req", path="answer", body=dict(body, then=[0]))
                    assert len(host.history) == before
                body["then"] = pick(d["then"])
                together = True
            say(conn, type="req", path="answer", body=body)
        else:
            acts = [a for a in s["actions"] if a["type"] not in ("pass", "end") and a.get("key") != "sell"]
            a = rng.choice(acts) if acts and rng.random() < .9 else rng.choice(s["actions"])
            a = {k: v for k, v in a.items() if k not in ("auto", "usable", "rates", "ways", "heat")}
            say(conn, type="req", path="act", body=dict(where, action=a))
        if not checked and step == 60:  # sauvegarde, rechargement, reconnexion
            checked = True
            for c in conns:
                say(c, type="req", path="view", body={"seat": screens[c]["mine"][-1]})
            say("local", type="req", path="save", body={"name": "essai"})
            before = json.loads(json.dumps(host.game.log))
            say("local", type="req", path="load", body={"name": "essai"})
            assert json.loads(json.dumps(host.game.log)) == before
            assert [x["id"] for x in host.seats] == [f"id{conns.index(c)}" for c in owner]
            if len(conns) > 1:
                deliver(host.disconnect("c1"))
                gone = [p["name"] for p, c in zip(screens["local"]["players"], owner) if c == "c1"]
                assert screens["local"]["offline"] == gone
                say("c1", type="hello", id="autre", name="P1")
                assert screens["local"]["offline"] == [] and len(screens["c1"]["mine"]) == phones[1]
    raise AssertionError("partie bloquée")


PHONES = ([1], [1, 1], [1, 1, 1], [1, 1, 1, 1], [1, 1, 1, 1, 1], [1, 2], [2, 1], [3], [2, 2], [1, 3, 1])

if __name__ == "__main__":
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    with tempfile.TemporaryDirectory() as saves:
        together = sum(run(seed, PHONES[seed % len(PHONES)], saves) for seed in range(games))
    assert together, "corporation et préludes jamais choisis ensemble"
    print(f"{games} parties terminées, dont en mode hybride (mains privées, sauvegarde, reconnexion, courbes)")

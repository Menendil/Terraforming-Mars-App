"""Parties complètes à travers le protocole des téléphones : python test_host.py"""
import json
import random
import sys
import tempfile

from host import Host


def run(seed, n, saves):
    rng = random.Random(seed)
    host = Host(saves)
    conns = ["local"] + [f"c{i}" for i in range(1, n)]
    screens = {}

    def deliver(out):
        for conn, line in out:
            msg = json.loads(line)
            assert msg["type"] != "error", msg
            if msg["type"] == "state":
                screens[conn] = msg["data"]

    def say(conn, **msg):
        deliver(host.receive(conn, json.dumps(msg)))

    for i, c in enumerate(conns):
        say(c, type="hello", id=f"id{i}", name=f"P{i}")
    say("local", type="req", path="new", body={"draft": seed % 2 == 0, "prelude": seed % 5 != 0})
    checked = False
    for step in range(20000):
        if host.game.over:
            return
        ready = [c for c in conns if screens[c]["decision"] or screens[c]["actions"]]
        assert ready, "personne ne peut jouer"
        conn = rng.choice(ready)
        s = screens[conn]
        me = conns.index(conn)
        assert s["viewer"] == me
        assert [c["name"] for c in s["hand"]] == [c["name"] for c in host.game.players[me].hand]
        d = s["decision"]
        if d:
            picks = rng.sample(range(len(d["options"])), rng.randint(d["min"], d["max"]))
            say(conn, type="req", path="answer", body={"picks": picks, "move": s["move"]})
        else:
            acts = [a for a in s["actions"] if a["type"] not in ("pass", "end") and a.get("key") != "sell"]
            a = rng.choice(acts) if acts and rng.random() < .9 else rng.choice(s["actions"])
            a = {k: v for k, v in a.items() if k not in ("auto", "usable")}
            say(conn, type="req", path="act", body={"action": a, "move": s["move"]})
        if not checked and step == 60:  # sauvegarde, rechargement, reconnexion
            checked = True
            before = json.loads(json.dumps(screens))
            say("local", type="req", path="save", body={"name": "essai"})
            say("local", type="req", path="load", body={"name": "essai"})
            for c in conns:
                for key in ("players", "hand", "cells", "log", "decision"):
                    assert screens[c][key] == before[c][key], (c, key)
            if n > 1:
                deliver(host.disconnect("c1"))
                assert screens["local"]["offline"] == ["P1"]
                say("c1", type="hello", id="autre", name="P1")
                assert screens["local"]["offline"] == []
    raise AssertionError("partie bloquée")


if __name__ == "__main__":
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    with tempfile.TemporaryDirectory() as saves:
        for seed in range(games):
            run(seed, 1 + seed % 5, saves)
    print(f"{games} parties à 1-5 téléphones terminées (mains privées, sauvegarde, reconnexion)")

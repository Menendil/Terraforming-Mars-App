"""Joue des parties complètes contre des IA, en passant par l'hôte : python test_ai.py [nombre]"""
import json
import random
import sys
import tempfile

import ai
from host import Host

FULL = {"venus": "both", "colonies": "both", "turmoil": "rules", "promo": "cards", "prelude2": "cards", "inedites": "cards"}

MAPS = ("Tharsis", "Vastitas Borealis", "Amazonis Planitia", "Utopia Planitia", "Terra Cimmeria", "Hellas", "Elysium")


class Client:
    """Un écran humain qui joue au hasard."""
    def __init__(self, seed, **options):
        random.seed(seed)
        self.rng, self.host = random.Random(seed), Host(tempfile.mkdtemp())
        self.host.receive("local", json.dumps({"type": "hello", "id": "h", "name": "Ada" if seed % 2 else "Moi"}))
        self.ask("new", **options)
        self.fair()

    def ask(self, path, **body):
        out = self.host.receive("local", json.dumps({"type": "req", "path": path, "body": body}))
        messages = [json.loads(m) for _, m in out]
        assert all(m["type"] != "error" for m in messages), messages[:1]
        self.state = next((m["data"] for m in reversed(messages) if m["type"] == "state"), None) or self.state

    def fair(self):
        self.host.table.strict = True
        for b in self.host.table.brains.values():
            b.budget = .3

    def pick(self, d):
        return self.rng.sample(range(len(d["options"])), self.rng.randint(d["min"], d["max"]))

    def step(self):
        s = self.state
        assert s["viewer"] in s["mine"] and s["viewer"] not in s["ai"]
        mine = {"seat": s["viewer"], "move": s["move"]}
        if s["thinking"] is not None and (self.rng.random() < .7 or not (s["decision"] or s["actions"])):
            self.ask("tick", n=s["tick"])
        elif s["decision"]:
            d = s["decision"]
            more = {"then": self.pick(d["then"])} if d["then"] else {}
            self.ask("answer", picks=self.pick(d), **more, **mine)
        else:
            a = self.rng.choice(s["actions"])
            self.ask("act", action={k: v for k, v in a.items() if k not in ("auto", "usable", "rates", "ways", "heat")}, **mine)


def play(seed):
    c = Client(seed, ext=(FULL, {}, {"venus": "both"}, FULL)[seed % 4], map=MAPS[seed % 7],
               ai={"count": 1 + seed % 4, "level": ("easy", "normal", "hard")[seed % 3]}, draft=seed % 3 == 1,
               prelude=seed % 6 != 5, test=seed % 2 == 1)
    for n in range(4000):
        if c.state["over"]:
            break
        if n == 150:  # une sauvegarde se rejoue à l'identique, sans refaire les calculs de l'IA
            scores = [c.host.game.score(p) for p in c.host.game.players]
            c.ask("save", name="essai")
            c.ask("load", name="essai")
            assert [c.host.game.score(p) for p in c.host.game.players] == scores
            c.fair()
        c.step()
    assert c.state["over"]
    return c


def hidden():
    """Dans ses essais, l'IA ne retrouve ni la pioche ni la main des autres."""
    c = Client(5, ext={}, ai={"count": 1, "level": "normal"})
    while c.host.game.generation < 3 or not ai.quiet(c.host.game):
        c.step()
    g, h = c.host.game, c.host
    seat = next(iter(h.table.brains))
    other = g.players[1 - seat]
    other.hand = other.hand or g.draw(4)
    before = ([x["name"] for x in g.deck], [x["name"] for x in other.hand], g.score(other))
    copies = [h.table.sandbox(g, h.history, seat)() for _ in range(5)]
    assert all([x["name"] for x in s.deck] != before[0] for s in copies)
    assert any([x["name"] for x in s.players[other.index].hand] != before[1] for s in copies)
    assert all([x["name"] for x in s.players[seat].hand] == [x["name"] for x in g.players[seat].hand] for s in copies)
    assert before == ([x["name"] for x in g.deck], [x["name"] for x in other.hand], g.score(other))  # vraie partie intacte


if __name__ == "__main__":
    hidden()
    total = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    for seed in range(total):
        play(seed)
    print(f"{total} parties avec des IA terminées (niveaux, extensions, draft, sauvegarde)")

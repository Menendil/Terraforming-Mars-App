"""Vérifications : chaque carte jouée une fois, puis des parties complètes au hasard.
Lancer : python test.py"""
import random
import sys

import texts
from engine import Game, load


def choose_randomly(g, rng):
    d = g.pending()
    if d:
        g.answer(rng.sample(range(len(d.options)), rng.randint(d.min, d.max)))
        return True
    return False


def random_game(seed, players, prelude=True, draft=False, map="Tharsis", goals="map"):
    rng = random.Random(seed)
    g = Game(players, seed=seed, prelude=prelude, draft=draft, map=map, goals=goals)
    for _ in range(20000):
        if g.over:
            return g
        if choose_randomly(g, rng):
            continue
        acts = g.turn_actions()
        useful = [a for a in acts if a["type"] not in ("pass", "end")
                  and not (a["type"] == "standard" and a["key"] == "sell")]
        g.act(rng.choice(useful) if useful and rng.random() < 0.9 else rng.choice(acts))
        for p in g.players:
            assert all(v >= 0 for v in p.res.values()), (p.res, g.log[-5:])
            assert p.prod["megacredits"] >= -5 and all(v >= 0 for k, v in p.prod.items()
                                                       if k != "megacredits"), (p.prod, g.log[-5:])
    raise AssertionError("partie bloquée")


def every_card(players, seed):
    """Force chaque carte en jeu dans une partie bien remplie."""
    rng = random.Random(seed)
    failed = []
    for card in load("cartes") + load("preludes") + load("corporations"):
        g = Game(players, seed=seed)
        while g.pending():
            choose_randomly(g, rng)
        p = g.players[g.active]
        for q in g.players:
            q.res.update({r: 60 for r in q.res})
            q.prod.update({r: 4 for r in q.prod})
            q.played += [c for c in load("cartes") if c["name"] in ("Tardigrades", "Fish", "Research", "Mine")]
            q.resources.update({"Fish": 3, "Tardigrades": 3})
        g.temperature, g.oxygen, g.oceans = -10, 6, 4
        try:
            if card["type"] == "corporation":
                g._collect(lambda: g.put_in_play(p, card))
            else:
                g._collect(lambda: g.put_in_play(p, card))
            g.run()
            n = 0
            while g.pending() and n < 50:
                choose_randomly(g, rng)
                n += 1
            if "action" in card and g.can_action(p, card):
                g._collect(lambda: g.use_card(p, card["name"]))
                g.run()
                while g.pending():
                    choose_randomly(g, rng)
            g.can_play(p, card)
            g.score(p)
            assert texts.card_text(card) or card.get("victoryPoints") is not None, "sans texte"
        except Exception as e:
            failed.append((card["name"], repr(e)))
    return failed


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    for players in (["A"], ["A", "B"], list("ABCDE")):
        for seed in range(3):
            bad = every_card(players, seed)
            assert not bad, bad[:10]
        print(f"{len(players)} joueur(s) : toutes les cartes jouées sans erreur")
    played = set()
    for seed in range(n):
        g = random_game(seed, list("ABCDE"[:1 + seed % 5]), prelude=seed % 5 != 0, draft=seed % 3 == 0,
                        map=("Tharsis", "Hellas", "Elysium")[seed % 7 % 3],
                        goals="random" if seed % 4 == 1 else "map")
        for p in g.players:
            g.score(p)
            played |= {c["name"] for c in p.played}
    print(f"{n} parties aléatoires terminées, {len(played)} cartes différentes jouées")

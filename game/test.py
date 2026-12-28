"""Vérifications : chaque carte jouée une fois, puis des parties complètes au hasard.
Lancer : python test.py"""
import random
import sys

import texts
from engine import Game, load, special_actions


def choose_randomly(g, rng):
    d = g.pending()
    if d:
        g.answer(rng.sample(range(len(d.options)), rng.randint(d.min, d.max)))
        return True
    return False


EXTENSIONS = ({}, {"venus": "both", "colonies": "both", "promo": "cards", "prelude2": "cards"},
              {"venus": "cards", "colonies": "cards"}, {"venus": "rules"}, {"colonies": "rules", "promo": "cards"})
ALL = EXTENSIONS[1]


def random_game(seed, players, prelude=True, draft=False, map="Tharsis", goals="map", ext=None):
    rng = random.Random(seed)
    g = Game(players, seed=seed, prelude=prelude, draft=draft, map=map, goals=goals, ext=ext)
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
            assert all(type(v) is str or v >= 0 for v in p.resources.values()), p.resources
        assert not g.government or g.queue, "le gouvernement mondial n'a pas rendu la main"
        assert all(len(t["owners"]) <= 3 and len(t["owners"]) <= t["track"] <= 6 for t in g.colony_tiles), g.colony_tiles
        for p in g.players:
            assert p.prod["megacredits"] >= -5 and all(v >= 0 for k, v in p.prod.items()
                                                       if k != "megacredits"), (p.prod, g.log[-5:])
    raise AssertionError("partie bloquée")


def every_card(players, seed):
    """Force chaque carte en jeu dans une partie bien remplie."""
    rng = random.Random(seed)
    failed = []
    for card in load("cartes") + load("extensions") + load("preludes") + load("corporations"):
        g = Game(players, seed=seed, ext=ALL)
        while g.pending():
            choose_randomly(g, rng)
        p = g.players[g.active]
        for q in g.players:
            q.res.update({r: 60 for r in q.res})
            q.prod.update({r: 4 for r in q.prod})
            q.played += [c for c in load("cartes") if c["name"] in ("Tardigrades", "Fish", "Research", "Mine")]
            q.resources.update({"Fish": 3, "Tardigrades": 3})
        payers = ("Dirigibles", "Carbon Nanosystems", "Martian Lumber Corp", "Cutting Edge Technology")
        p.played += [c for c in load("extensions") if c["name"] in payers]  # autres moyens de payer, remises
        p.resources.update({"Dirigibles": 3, "Carbon Nanosystems": 3})
        g.temperature, g.oxygen, g.oceans, g.venus = -10, 6, 4, 10
        for t in g.colony_tiles[:2]:
            t.update(active=True, owners=[p.index])
        p.attackers = {q.index for q in g.players if q is not p}
        try:
            if card.get("cost") is not None:
                assert g.card_payment(p, card)
            if card["type"] == "corporation":
                g._collect(lambda: g.put_in_play(p, card))
            else:
                g._collect(lambda: g.put_in_play(p, card))
            g.run()
            n = 0
            while g.pending() and n < 50:
                choose_randomly(g, rng)
                n += 1
            if ("action" in card or card["name"] in special_actions()) and g.can_action(p, card):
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


def extension_rules():
    """Points de règles vérifiés un par un."""
    from engine import extension_cards
    names = {m: {c["name"] for c in extension_cards({"venus": m})} for m in ("cards", "rules", "both")}
    assert names["both"] >= names["cards"] | names["rules"] and not names["cards"] & names["rules"]
    tags = {t for c in extension_cards({"venus": "cards", "colonies": "cards"}) for t in c["tags"]}
    assert "venus" not in tags
    rng = random.Random(1)
    g = Game(["A", "B"], seed=1, ext=ALL)
    while g.pending():
        choose_randomly(g, rng)
    p, q = g.players[g.active], g.players[1 - g.active]
    p.res["megacredits"] = q.res["megacredits"] = 50
    p.trade_offset = p.trade_discount = 0
    moon = {"name": "Lune", "active": True, "track": 3, "owners": [q.index], "visitor": None}
    g.colony_tiles[0] = moon
    g.act({"type": "trade", "index": 0, "pay": "megacredits"})
    assert (p.res["megacredits"], q.res["megacredits"]) == (50 - 9 + 7, 52)
    assert moon["track"] == 1 and moon["visitor"] == p.index and p.trades == p.fleets
    assert not any(a["type"] == "trade" for a in g.turn_actions() if g.players[g.active] is p)
    # Vénus : 8 % donne une carte, 16 % un NT de plus, et rien pendant la phase du gouvernement mondial
    g.venus, tr, hand = 6, p.tr, len(p.hand)
    g.raise_global(p, "venus", 5)
    assert (g.venus, p.tr, len(p.hand)) == (16, tr + 6, hand + 1)
    g.government = True
    g.raise_global(p, "venus", 1)
    assert (g.venus, p.tr) == (18, tr + 6)
    g.government = False
    # remises : prix de départ, remise et prix net
    p.next_discount = 0
    p.played = [c for c in load("extensions") if c["name"] == "Cutting Edge Technology"]
    card = next(c for c in load("cartes") if c["name"] == "Birds")
    assert g.cost(p, card) == card["cost"] - 2
    # flotteurs de Dirigibles : 3 M€ chacun pour une carte Vénus
    p.played += [c for c in load("extensions") if c["name"] == "Dirigibles"]
    p.resources["Dirigibles"] = 4
    p.res["megacredits"] = 10
    shade = next(c for c in load("extensions") if c["name"] == "Orbital Reflectors")  # 26 M€, badges Vénus et espace
    p.res["titanium"] = 1
    assert g.card_payment(p, shade) is None  # 3 + 12 + 10 M€ : il manque 1 M€
    p.res["titanium"] = 2
    assert g.card_payment(p, shade) == {"titanium": 2, "Dirigibles": 4, "megacredits": 8}


if __name__ == "__main__":
    extension_rules()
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
                        goals="random" if seed % 4 == 1 else "map", ext=EXTENSIONS[seed % 11 % 5])
        for p in g.players:
            g.score(p)
            played |= {c["name"] for c in p.played}
    if n >= 100:
        every = {c["name"] for c in load("extensions")}
        assert len(every & played) > .8 * len(every), sorted(every - played)
    print(f"{n} parties aléatoires terminées, {len(played)} cartes différentes jouées")

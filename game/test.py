"""Vérifications : chaque carte jouée une fois, puis des parties complètes au hasard.
Lancer : python test.py"""
import json
import random
import sys
from copy import deepcopy

import special
import texts
import view
from engine import Game, extension_cards, load, special_actions, starters


def choose_randomly(g, rng):
    d = g.pending()
    if d:
        g.answer(rng.sample(range(len(d.options)), rng.randint(d.min, d.max)))
        return True
    return False


EXTENSIONS = ({}, {"venus": "both", "colonies": "both", "turmoil": "rules", "promo": "cards", "prelude2": "cards"},
              {"inedites": "cards"}, {"venus": "both", "colonies": "both", "turmoil": "rules", "promo": "cards", "prelude2": "cards", "inedites": "cards"},
              {"venus": "cards", "colonies": "cards"}, {"turmoil": "rules"},
              {"colonies": "rules", "promo": "cards", "venus": "rules"})
ALL = EXTENSIONS[1]
MAPS = [m["name"] for m in load("maps")]  # Amazonis en dernier : MarsBot n'y joue pas


def random_game(seed, players, prelude=True, draft=False, map="Tharsis", goals="map", ext=None, automa=None, test=()):
    rng = random.Random(seed)
    g = Game(players, seed=seed, prelude=prelude, draft=draft, map=map, goals=goals, ext=ext, automa=automa, test=test)
    size = None
    for _ in range(20000):
        if g.over:
            return g
        d = g.pending()
        if d and d.kind == "choice":  # deux boutons identiques ne permettent pas de choisir
            labels = [o["label"] for o in d.options]
            assert len(set(labels)) == len(labels), (d.title, labels)
        if choose_randomly(g, rng):
            continue
        # aucune carte perdue ni en double : pioche, défausse, mains et cartes jouées
        cards = [c["name"] for c in g.deck + g.discard] + [
            c["name"] for p in g.players for c in p.hand + [x for x in p.played if x["type"] not in ("corporation", "prelude")]]
        if g.automa:
            cards += [c["name"] for c in g.automa.cards + g.automa.deck if not isinstance(c, str)]
        size = size or len(cards)
        assert len(cards) == size == len(set(cards)), "carte perdue ou en double"
        if g.turmoil:
            t = g.turmoil
            for who in [p.index for p in g.players] + [-1]:
                total = t.reserve[who] + (t.chairman == who) + sum(a["delegates"].get(who, 0) for a in t.parties.values())
                assert total == (14 if who == -1 else 7) and t.reserve[who] >= 0, (who, total)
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
    for card in load("cartes") + load("extensions") + load("preludes") + load("corporations") + load("prelude2") + load("inedites"):
        g = Game(players, seed=seed, ext=EXTENSIONS[3])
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
        g.turmoil.ruling = "Reds" if seed % 2 else "Unity"
        g.turmoil.chairman, g.turmoil.reserve[-1] = -1, 5
        g.turmoil.send(-1, "Greens"), g.turmoil.send(-1, "Greens"), g.turmoil.send(p.index, "Mars First")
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
    floating = {"Nitrogen from Titan", "Jovian Lanterns", "Jupiter Floating Station", "Titan Shuttles"}
    for venus in ("off", "cards", "rules", "both"):
        for colonies in ("cards", "both"):
            for rules in (4, 5, 6):
                got = {c["name"] for c in extension_cards({"venus": venus, "colonies": colonies}, rules)}
                assert floating & got == (floating if rules == 4 or venus in ("rules", "both") else set())
    # sans la mécanique de Vénus : aucune carte à flotteurs, ni la tuile Titan
    for ext in ({"colonies": "both", "promo": "cards", "venus": "cards", "turmoil": "rules", "prelude2": "cards"},
                {"colonies": "cards", "promo": "cards"}, {"colonies": "rules"}):
        got = extension_cards(ext)
        assert not [c["name"] for c in got if "lotteur" in texts.card_text(c) + texts.requirement_text(c)
                    or c.get("resourceType") == "Floater"]
        assert all(t["name"] != "Titan" for seed in range(30) for t in Game(["A", "B"], seed=seed, ext=ext).colony_tiles)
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


def table_rules():
    """Récompenses, sens du draft et défausse."""
    g = Game(["A", "B", "C", "D"], seed=3)
    g.funded = {0: 0}

    def points(*values):
        g.measure = lambda p, counter: values[p.index]
        return [g.score(p)["Récompenses"] for p in g.players]
    assert points(4, 3, 2, 1) == [5, 2, 0, 0]
    assert points(4, 4, 3, 1) == [5, 5, 0, 0]  # égalité au premier rang : pas de deuxième
    assert points(4, 3, 3, 1) == [5, 2, 2, 0]
    g = Game(["A", "B"], seed=3)
    g.funded = {0: 0}
    g.measure = lambda p, counter: 2 - p.index
    assert [g.score(p)["Récompenses"] for p in g.players] == [5, 0]  # à deux, rien pour le second
    ways = []
    g = Game(["A", "B", "C"], seed=3, draft=True)
    for g.generation in (1, 2, 3, 4):
        ways.append(g.draft_way())
    assert ways == [1, -1, 1, -1]  # impaire : à gauche ; paire : à droite
    g = Game(["A", "B", "C"], seed=3)
    g.queue.clear()
    got = []
    g._collect(lambda: g.draft_cards([[1, 2], [3, 4], [5, 6]], [[], [], []], got.append, None, 1))
    for _ in range(3):
        g.answer([0])
    assert got == [[[1, 6], [3, 2], [5, 4]]]  # le reste de A est allé à B, le joueur suivant
    g.deck, g.discard = [{"name": "x"}], [{"name": "y"}]
    assert [c["name"] for c in g.draw(1)] == ["x"] and len(g.discard) == 1
    assert [c["name"] for c in g.draw(1)] == ["y"]  # la défausse ne revient que pioche épuisée


def prelude2_rules():
    """Corporations et préludes de Prélude 2 : une vérification par carte."""
    new = {c["name"]: c for c in load("prelude2")}
    pool = {c["name"]: c for c in load("cartes")}

    def fresh(*names, players=("A", "B"), **kw):
        g = Game(list(players), seed=6, **kw)
        rng = random.Random(6)
        while g.pending():
            choose_randomly(g, rng)
        p = g.players[g.active]
        p.played, p.hand, p.actions_done = [], g.draw(5), 0
        p.res.update({r: 0 for r in p.res})
        dict.update(p.prod, {r: 0 for r in p.prod})
        g.temperature, g.oxygen, g.oceans = -30, 0, 0
        for n in names:
            put(g, p, new[n])
        return g, p

    def put(g, p, card, *picks):
        g._collect(lambda: g.put_in_play(p, card))
        g.run()
        for i in picks:
            g.answer(i if isinstance(i, list) else [i])

    def pick(g, text):
        g.answer([next(i for i, o in enumerate(g.pending().options) if text in o["label"])])

    # sans l'option, rien ; avec, 5 corporations et 15 préludes ; pas de Recession contre MarsBot
    from engine import starters
    on = {"prelude2": "cards"}
    assert len(starters("corporation", on, 3)) - len(starters("corporation", {}, 3)) == 5
    assert len(starters("prelude", on, 3)) - len(starters("prelude", {}, 3)) == 15
    for more, n in (({"venus": "both"}, 19), ({"colonies": "rules"}, 18), ({"turmoil": "rules"}, 18), ({"venus": "cards"}, 15),
                    (ALL, 25)):
        assert len(starters("prelude", {**more, **on}, 4)) - len(starters("prelude", {}, 4)) == n
    assert len(starters("prelude", ALL, 3)) - len(starters("prelude", {}, 3)) == 15  # parties 1.8 : même pioche
    assert len(starters("prelude", on, 2)) == len(starters("prelude", {}, 3))
    assert len(starters("prelude", on, 3, "normal")) - len(starters("prelude", {}, 3)) == 14
    g, p = fresh("Nirgal Enterprises")
    g.claimed, g.funded, p.tr = {}, {}, 35
    g.act({"type": "milestone", "index": 0})
    g.act({"type": "award", "index": 0})
    assert p.res["megacredits"] == 0 and len(g.claimed) == len(g.funded) == 1
    g, p = fresh("Palladin Shipping")
    put(g, p, pool["Comet"])  # l'océan se pose avant les réactions
    while g.pending():
        choose_randomly(g, random.Random(1))
    assert p.res["titanium"] == 6
    g, p = fresh("Sagitta Frontier Services")
    assert p.res["megacredits"] == 4 and not p.hand[-1]["tags"] and p.hand[-1]["type"] != "event"
    put(g, p, pool["Mine"])  # un seul badge
    assert p.res["megacredits"] == 5
    g, p = fresh("Ecotec")
    assert p.res["plants"] == 2 and p.prod["plants"] == 1
    g, p = fresh("Spire")
    assert p.resources["Spire"] == 1
    p.resources["Spire"], p.res["megacredits"] = 4, 10
    assert not g.can_standard(p, "city") and g.can_standard(p, "asteroid") and g.can_standard(p, "aquifer")
    g.act({"type": "standard", "key": "asteroid"})
    assert [o["label"][0] for o in g.pending().options] == ["2", "3", "4"]
    pick(g, "3 science")
    assert (p.resources["Spire"], p.res["megacredits"], g.temperature) == (1, 2, -28)
    g, p = fresh("Applied Science", "Floating Trade Hub")
    g.act({"type": "card", "name": "Applied Science"})
    pick(g, "titane")
    assert p.resources["Applied Science"] == 5 and p.res["titanium"] == 1
    p.resources["Floating Trade Hub"] = 3
    g.act({"type": "card", "name": "Floating Trade Hub"})
    pick(g, "Retirer 3")
    pick(g, "acier")
    assert p.res["steel"] == 3 and p.resources["Floating Trade Hub"] == 0
    g, p = fresh("Board of Directors")
    p.res["megacredits"], size, top = 12, len(g.prelude_deck), g.prelude_deck[-1]
    g.act({"type": "card", "name": "Board of Directors"})
    g.answer([])
    assert p.resources["Board of Directors"] == 4 and g.prelude_deck[0] is top and len(g.prelude_deck) == size
    g, p = fresh("Board of Directors")
    p.res["megacredits"] = 12
    g.prelude_deck.append(next(c for c in load("preludes") if c["name"] == "Donation"))
    g.act({"type": "card", "name": "Board of Directors"})
    g.answer([0])
    assert p.resources["Board of Directors"] == 3 and p.res["megacredits"] == 21 and p.has("Donation")
    g, p = fresh()
    put(g, p, new["Focused Organization"], 1)
    assert len(p.hand) == 6 and p.res["steel"] == 1
    g.act({"type": "card", "name": "Focused Organization"})
    g.answer([0])
    pick(g, "chaleur")
    assert len(p.hand) == 6 and p.res["steel"] == 0 and p.res["heat"] == 1
    g, p = fresh()
    dict.update(p.prod, megacredits=-3, steel=2)
    assert not g.can_play(p, new["Industrial Complex"], free_cost=True)
    p.res["megacredits"] = 20
    g._collect(lambda: g.play_prelude(p, new["Industrial Complex"]))
    g.run()
    assert p.res["megacredits"] == 2 and list(p.prod.values()) == [1, 2, 1, 1, 1, 1]
    g, p = fresh("Main Belt Asteroids")
    g.act({"type": "card", "name": "Main Belt Asteroids"})
    assert p.resources["Main Belt Asteroids"] == p.res["titanium"] == 1
    g, p = fresh("Nobel Prize")
    assert all(c["requirements"] for c in p.hand[-2:]) and g.card_points(p, new["Nobel Prize"]) == 2
    g, p = fresh()
    tr, p.tr_blocked = p.tr, False
    put(g, p, new["Preservation Program"])
    assert p.tr == tr + 4  # joué pendant la phase d'action : son premier NT est perdu
    g.raise_tr(p, 1)
    assert p.tr == tr + 5
    p.tr_blocked, p.tr_raised = False, False
    g.raise_tr(p, 1)
    assert p.tr == tr + 5 and not p.tr_raised
    g, p = fresh()
    put(g, p, new["Project Eden"])
    pick(g, "3 cartes")
    g.answer([0, 1, 2])
    for what in ("océan", "ville"):
        pick(g, what)
        g.answer([0])
    if g.pending().kind == "choice":
        pick(g, "forêt")
    g.answer([0])
    assert len(p.hand) >= 2 and g.oceans == 1 and g.oxygen == 1 and not g.queue
    g, p = fresh()
    q = g.players[1 - p.index]
    q.res["megacredits"] = 3
    before = q.prod["megacredits"]
    put(g, p, new["Recession"])
    assert p.res["megacredits"] == 10 and q.res["megacredits"] == 0 and q.prod["megacredits"] == before - 1
    dict.update(q.prod, megacredits=-5)
    assert not g.can_play(p, new["Recession"], free_cost=True)
    g, p = fresh("Soil Bacteria")
    assert p.res["plants"] == 4 and all("microbe" in c["tags"] for c in p.hand[-2:])
    g, p = fresh("Space Lanes")
    assert p.res["titanium"] == 3
    for card in ({"cost": 9, "tags": ["earth", "jovian"]}, {"cost": 9, "tags": ["jovian", "jovian"]}):
        assert g.cost(p, dict(card, name="x")) == 5
    assert g.cost(p, {"name": "x", "cost": 9, "tags": ["space"]}) == 9
    g, p = fresh("Suitable Infrastructure")
    p.res["megacredits"], p.actions_done = 22, 0
    g.act({"type": "standard", "key": "power"})
    assert p.res["megacredits"] == 13
    g.act({"type": "standard", "key": "power"})
    assert p.res["megacredits"] == 4  # une fois par action
    g, p = fresh("Terraforming Deal")
    g.raise_tr(p, 3)
    assert p.res["megacredits"] == 6
    g, p = fresh("World Government Advisor")
    tr = p.tr
    g.act({"type": "card", "name": "World Government Advisor"})
    assert len(g.pending().options) == 3
    pick(g, "température")
    assert g.temperature == -28 and p.tr == tr and not g.government
    # ceux qui demandent Vénus, Colonies ou Turmoil
    from extensions import FLOATER_CARDS
    assert FLOATER_CARDS <= {c["name"] for c in load("extensions")}, FLOATER_CARDS - {c["name"] for c in load("extensions")}
    g, p = fresh(ext=ALL)
    g.turmoil.ruling, tr, have = "Greens", p.tr, len(p.hand)
    put(g, p, new["Atmospheric Enhancers"])
    pick(g, "Oxygène")
    assert g.oxygen == 2 and p.tr == tr + 2 and len(p.hand) == have + 2
    assert all(c["name"] in FLOATER_CARDS or c.get("resourceType") == "Floater" for c in p.hand[-2:])
    put(g, p, new["Planetary Alliance"])
    assert "jovian" in p.hand[-2]["tags"] and "venus" in p.hand[-1]["tags"] and p.tr == tr + 4
    put(g, p, new["Venus Contract"])
    g.venus, p.res["megacredits"] = 0, 0
    put(g, p, new["Venus L1 Shade"])
    assert g.venus == 6 and p.res["megacredits"] == 9
    g.government = True
    g.raise_global(p, "venus", 1)
    g.government = False
    assert p.res["megacredits"] == 9  # rien quand c'est le gouvernement mondial
    moon, io = ({"name": n, "active": True, "track": 1, "owners": [], "visitor": None} for n in ("Lune", "Io"))
    off = {"name": "Titan", "active": False, "track": 1, "owners": [], "visitor": None}
    g.colony_tiles[:] = [moon, io, off]
    put(g, p, new["Colony Trade Hub"])
    p.res["megacredits"] = 0
    put(g, p, new["Early Colonization"])
    assert [t["track"] for t in g.colony_tiles] == [3, 3, 1]
    pick(g, "Lune")
    assert moon["owners"] == [p.index] and p.res["megacredits"] == 2
    q, have = g.players[1 - p.index], len(p.hand)
    g._collect(lambda: g.build_colony(q, only=["Io"]))
    g.run()
    assert p.res["megacredits"] == 4  # les colonies des autres aussi
    put(g, p, new["Old Mining Colony"])
    g.answer([0])  # Io est la seule tuile libre : il ne reste qu'à défausser
    assert len(p.hand) == have - 1 and io["owners"] == [q.index, p.index]
    t = g.turmoil
    for area in t.parties.values():
        area.update(delegates={}, leader=None)
    t.reserve.update({0: 7, 1: 7})
    put(g, p, new["Corridors of Power"])
    have = len(p.hand)
    t.send(p.index, "Reds")
    t.send(p.index, "Reds")
    assert len(p.hand) == have + 1  # une seule fois : il devient chef, puis le reste
    for _ in range(3):
        t.send(q.index, "Reds")
    t.send(p.index, "Reds")
    assert len(p.hand) == have + 1 and t.parties["Reds"]["leader"] == q.index  # à égalité, le chef garde sa place
    t.send(p.index, "Reds")
    assert len(p.hand) == have + 2
    put(g, p, new["High Circles"])
    assert t.influence_bonus[p.index] == 1
    pick(g, "Verts")
    assert any("party" in r for r in p.hand[-1]["requirements"])
    assert t.parties["Greens"]["delegates"][p.index] == 2
    t.reserve[p.index] = 3
    put(g, p, new["Rise to Power"])
    n = 0
    while g.pending():
        g.answer([n])
        n += 1
    assert n == 3


def hidden_scores():
    """Scores dans les fiches : de tous, le sien seulement, ou aucun ; tout s'affiche à la fin."""
    from view import new_game, state
    meta = {"names": ["A", "B", "C"], "seed": 2, "prelude": True, "draft": False, "rules": 4}
    for setting in ("all", "mine", "none", True, False):  # vrai et faux : parties d'avant la 1.14
        g = new_game(dict(meta, scores=setting))
        for seat in range(3):
            seen = [p["score"] is not None for p in state(g, seat)["players"]]
            assert seen == [setting in ("all", True) or setting in ("mine", False) and i == seat for i in range(3)]
        g.over = True
        assert all(p["score"] for p in state(g, 0)["players"])
    assert state(new_game(meta), 0)["players"][1]["score"]


def shown_on_cards():
    """Ce que l'écran dit d'une carte : jouable, trop chère, prérequis à venir ou dépassé ; classement des récompenses."""
    from view import availability, ranking, state
    cards = {c["name"]: c for c in load("cartes")}
    g = Game(["A", "B", "C"], seed=5)
    rng = random.Random(5)
    first = state(g)["decision"]  # corporation pas encore choisie : aucun budget annoncé
    assert first["chosen"] == [] and all(c["avail"]["need"] is None for c in first["refs"])
    while not g.players[0].preview:
        choose_randomly(g, rng)
    p, preview = g.players[0], [c["name"] for c in g.players[0].preview]
    before = dict(p.res), dict(p.prod), list(p.played)
    d = state(g, 0)["decision"]
    assert [c["name"] for c in d["chosen"]] == preview and len(preview) == 3
    assert all(o["card"]["avail"]["have"] >= p.preview[0]["startingMegaCredits"] - 20 for o in d["options"])
    assert before == (p.res, p.prod, p.played)
    while g.pending():
        choose_randomly(g, rng)
    p = g.players[g.active]
    p.played, p.next_bonus, p.next_discount = [], 0, 0
    p.res.update(dict.fromkeys(p.res, 0), megacredits=10)
    kinds = lambda name: [w[0] for w in availability(g, p, cards[name])["why"]]
    g.temperature, g.oxygen, g.oceans = -30, 0, 0
    assert kinds("Kelp Farming") == ["wait"] and kinds("Colonizer Training Camp") == []
    g.oxygen = 6
    assert kinds("Colonizer Training Camp") == ["never"]
    assert "actuel : 6 %" in availability(g, p, cards["Colonizer Training Camp"])["why"][0][1]
    p.played = [{"name": "x", "type": "active", "tags": [], "requirementBonus": {"steps": 2}}]
    assert kinds("Colonizer Training Camp") == []  # un effet du joueur repousse la limite
    p.played = []
    assert kinds("Mass Converter") == ["player"]  # 5 badges science
    a = availability(g, p, cards["Asteroid"])
    assert a["why"] == [] and (a["need"], a["have"]) == (14, 10)
    p.res["titanium"] = 2
    assert availability(g, p, cards["Asteroid"])["need"] == 8
    for c in g.players[0].hand + g.players[1].hand + list(cards.values()):  # même verdict que le moteur
        a = availability(g, p, c)
        assert (not a["why"] and a["need"] <= a["have"]) == g.can_play(p, c), c["name"]
    award = {"counter": "tr"}
    for q, n in zip(g.players, (20, 25, 25)):
        q.tr = n
    assert ranking(g, award) == [[1, 1, 25], [1, 2, 25], [3, 0, 20]]


def payments():
    """Actions payables en métal ou en chaleur : l'écran l'annonce, le joueur choisit, rien ne part sans son accord."""
    cards = {c["name"]: c for c in load("cartes") + load("extensions")}

    def fresh(names, corp=None, **res):
        g = Game(["A", "B"], seed=1, ext=ALL)
        while g.pending():
            choose_randomly(g, random.Random(1))
        p = g.players[g.active]
        p.played = [cards[n] for n in names]
        p.first_actions, p.used, p.resources = [], set(), {}
        p.res.update(dict.fromkeys(p.res, 0), **res)
        for q in g.players:
            q.hand = []
        return g, p, lambda name: next(a for a in view.state(g)["actions"] if a.get("name") == name)
    # Directed Impactors : 6 M€, titane accepté
    g, p, action = fresh(["Directed Impactors"], megacredits=2, titanium=3)
    [way] = action("Directed Impactors")["ways"]
    assert (way["choice"], way["cost"], way["auto"], way["usable"]) == (1, 6, {"titanium": 2}, ["titanium"])
    before = json.dumps([p.res, sorted(p.used), p.actions_done])
    for wrong in ({"choice": 1, "payment": {"titanium": 1}}, {"choice": 1, "payment": {"titanium": 4}}, {"choice": 1, "payment": {"titanium": -1}},
                  {"choice": 1, "payment": {"steel": 1}}, {"choice": 0, "payment": {}}, {"choice": 7}, {"payment": {"titanium": 2}}):
        try:
            g.act({"type": "card", "name": "Directed Impactors", **wrong})
            raise AssertionError(wrong)
        except ValueError:
            assert json.dumps([p.res, sorted(p.used), p.actions_done]) == before
    g.act({"type": "card", "name": "Directed Impactors", "choice": 1, "payment": {"titanium": 2}})
    assert (p.res["megacredits"], p.res["titanium"], p.resources["Directed Impactors"]) == (2, 1, 1) and g.wanted is None and g.chosen is None
    # Assez de M€ : ils passent d'abord, mais le métal reste proposé ; les deux options sont là
    g, p, action = fresh(["Directed Impactors"], megacredits=20, titanium=3)
    p.resources["Directed Impactors"] = 1
    ways = action("Directed Impactors")["ways"]
    assert [w["choice"] for w in ways] == [0, 1] and ways[1]["auto"] == {"titanium": 0} and not ways[0]["usable"]
    start = g.temperature
    g.act({"type": "card", "name": "Directed Impactors", "choice": 0, "payment": {}})
    assert g.temperature == start + 2 and p.res["megacredits"] == 20, (start, g.temperature, p.res)
    g, p, action = fresh(["Water Import From Europa"], megacredits=75, titanium=1)
    assert action("Water Import From Europa")["ways"][0]["auto"] == {"titanium": 0}
    g.act({"type": "card", "name": "Water Import From Europa", "payment": {"titanium": 0}})
    assert p.res["titanium"] == 1 and p.res["megacredits"] == 63
    # Sans métal, pas de fenêtre inutile
    g, p, action = fresh(["Directed Impactors", "Electro Catapult"], megacredits=20, plants=1, steel=1)
    assert action("Directed Impactors")["ways"] == [] and action("Electro Catapult")["ways"] == []
    # Electro Catapult : deux boutons différents
    g.act({"type": "card", "name": "Electro Catapult"})
    assert [o["label"] for o in g.pending().options] == ["1 plante → Gagnez 7 M€", "1 acier → Gagnez 7 M€"]
    # St. Joseph : acier ; Helion : chaleur, annoncée partout
    g, p, action = fresh(["St. Joseph of Cupertino Mission"], megacredits=4, steel=2)
    next(c for c in g.cells.values() if c["kind"] == "land" and not c["tile"]).update(tile="city", owner=p.index)
    assert action("St. Joseph of Cupertino Mission")["ways"][0]["auto"] == {"steel": 1}
    g.act({"type": "card", "name": "St. Joseph of Cupertino Mission", "payment": {"steel": 2}})
    assert (p.res["megacredits"], p.res["steel"]) == (3, 0)
    helion = next(c for c in load("corporations") if c["name"] == "Helion")
    g, p, action = fresh(["Search For Life"], heat=30, megacredits=6)
    p.played.append(helion)
    acts = {(a["type"], a.get("key")): a for a in view.state(g)["actions"]}
    assert acts["standard", "power"]["heat"] == 5 and acts["standard", "asteroid"]["heat"] == 8 and acts["heat", None]["heat"] == 0
    assert action("Search For Life")["ways"] == []
    p.res["megacredits"] = 0
    assert action("Search For Life")["ways"][0]["auto"] == {"heat": 1}
    g.act({"type": "card", "name": "Search For Life", "payment": {"heat": 1}})
    assert p.res["heat"] == 29
    g.ask(p, "Acheter cette carte pour 3 M€ ?", [{"card": cards["Birds"]}], lambda sel: None, 0, 1, kind="cards")
    assert view.heat_price(g, g.pending()) == {"each": False, "cost": 3}
    # Chaque façon annoncée est payable, et l'action part comme annoncé
    for c in cards.values():
        if "action" not in c and c["name"] not in special.PRICES:
            continue
        for money in (0, 3, 40):
            g, p, action = fresh([c["name"]], megacredits=money, steel=9, titanium=9, energy=3)
            p.resources[c["name"]] = 0
            a = next((a for a in view.state(g)["actions"] if a.get("name") == c["name"]), None)
            for w in (a or {}).get("ways", []):
                s = deepcopy(g)
                q = s.players[p.index]
                s.act({"type": "card", "name": c["name"], "payment": w["auto"], **({} if w["choice"] is None else {"choice": w["choice"]})})
                paid = money - q.res["megacredits"]
                assert paid <= max(0, w["cost"] - sum(n * w["rates"][r][1] for r, n in w["auto"].items())), c["name"]


def forecasts():
    """Effets variables : la valeur annoncée est celle que donne le moteur quand on joue la carte."""
    from forecast import forecast, varies
    every = load("cartes") + load("extensions")
    checked = set()
    for seed in range(30):
        g = Game(["A", "B", "C"], seed=seed, ext=ALL)
        rng = random.Random(seed)
        for _ in range(60 + 25 * seed):
            if g.over:
                break
            if not choose_randomly(g, rng):
                g.act(rng.choice(g.turn_actions()))
        while not g.over and g.pending():
            choose_randomly(g, rng)
        if g.over:
            continue
        p = g.players[g.active]
        p.played = [c for c in p.played if c["name"] not in ("Suitable Infrastructure",)]
        for card in every:
            if any(c["name"] == card["name"] for c in p.played):
                continue
            state = json.dumps([[q.res, q.prod, q.tr, q.resources, [c["name"] for c in q.played + q.hand]] for q in g.players])
            rows = forecast(g, p, card)
            assert state == json.dumps([[q.res, q.prod, q.tr, q.resources, [c["name"] for c in q.played + q.hand]] for q in g.players]), card["name"]
            b = card.get("behavior") or {}
            for kind, now in (("production", p.prod), ("stock", p.res)):
                told = {r["res"]: r["n"] for r in rows if r["kind"] == kind and not r["action"] and r["who"] is None and not r["most"]}
                if not told:
                    assert not any(varies(v) for v in b.get(kind, {}).values()), card["name"]
                    continue
                # le même effet, joué pour de bon dans une copie
                s = deepcopy(g)
                q = s.players[p.index]
                before = dict(q.prod if kind == "production" else q.res)
                q.played.append(card)
                fixed = {r: v for r, v in b.get(kind, {}).items() if not varies(v)}
                s.apply_behavior(q, card, {kind: b.get(kind, {})})
                if card["name"] in special.PLAY and card["name"] != "Shipment to Earth":
                    s._collect(lambda: special.PLAY[card["name"]](s, q, card))
                after = q.prod if kind == "production" else q.res
                for r, n in told.items():
                    if card["name"] != "Productive Outpost":
                        assert after[r] - before[r] == n + fixed.get(r, 0), (card["name"], r, n, after[r] - before[r])
                        checked.add(card["name"])
    assert len(checked) > 35, len(checked)
    g = Game(["A", "B"], seed=1)
    while g.pending():
        choose_randomly(g, random.Random(1))
    p, q = g.players
    cards = {c["name"]: c for c in every}
    told = lambda name: [(r["kind"], r["res"], r["n"], r["who"]) for r in forecast(g, p, cards[name])]
    q.res["plants"], q.played = 2, []
    assert told("Asteroid") == [("stock", "plants", -2, 1)]
    q.res["plants"] = 0
    assert told("Asteroid") == [("none", None, 0, None)]
    g.temperature = 6
    assert ("tr", None, 1, None) in told("Deimos Down")
    p.played = [cards["Io Mining Industries"]]
    assert told("Terraforming Ganymede") == [("tr", None, 3, None)] and told("Water Import From Europa") == [("vp", None, 2, None)]


def test_mode():
    """Mode test : l'humain choisit parmi tout, l'IA garde son tirage, et rien n'est pioché deux fois."""
    for parallel in (True, False):
        g = Game(["A", "B"], seed=3, test=[0], parallel=parallel, ext={"prelude2": "cards"})
        corps, preludes = len(load("corporations")) + 5, len(load("preludes")) + 15
        d = g.pending_for(0)
        assert len(d.options) == corps - 2 and len(g.followup(d).options) == preludes - 4
        names = [o["card"]["name"] for o in d.options]
        assert names == sorted(names)
        rng = random.Random(1)
        while g.pending():
            choose_randomly(g, rng)
        mine = {g.players[0].corp["name"]} | {c["name"] for c in g.players[0].played if c["type"] == "prelude"}
        assert not mine & {c["name"] for c in g.corp_deck + g.prelude_deck}
    for seed in range(12):  # parties complètes, tout le monde choisit
        players = ["A", "B", "C", "D"][:2 + seed % 3]
        random_game(seed, players, prelude=seed % 4 != 3, draft=seed % 2 == 1,
                    ext=EXTENSIONS[seed % len(EXTENSIONS)], test=range(len(players)))


def new_maps():
    """Utopia, Vastitas, Cimmeria et Amazonis : cases, bonus propres, pistes et objectifs."""
    maps = {m["name"]: m for m in load("maps")}
    assert len(maps) == 7
    for m in maps.values():
        assert m["rows"] == ([6, 7, 8, 9, 10, 11, 10, 9, 8, 7, 6] if m["name"] == "Amazonis Planitia" else [5, 6, 7, 8, 9, 8, 7, 6, 5])
        assert len(m["spaces"]) == sum(m["rows"])
        assert sum(s["kind"] == "ocean" for s in m["spaces"]) == (15 if m["name"] == "Amazonis Planitia" else 12)
    goals = load("objectifs")
    assert all(sum(g["map"] == m for g in goals[k]) == 5 for m in maps for k in goals)

    def fresh(name, ext=None, players=("A", "B"), **kw):
        g = Game(list(players), seed=4, map=name, ext=ext, **kw)
        rng = random.Random(2)
        while g.pending():
            choose_randomly(g, rng)
        for p in g.players:
            if not p.bot:
                p.played, p.res, p.tr = [], dict.fromkeys(p.res, 0), 20
                p.first_actions = []
                for r in p.prod:
                    p.prod[r] = 0
        g.active = 0
        return g, g.players[0]

    def spot(g, bonus):
        return next(c for c in g.cells.values() if bonus in c["bonus"] and c["tile"] is None)

    def put(g, p, cell, tile="special"):
        g._collect(lambda: g.put_tile(p, cell, tile))
        g.run()
    # Vastitas : 4 M€ pour 2 °C, interdit sans l'argent ; les délégués n'existent qu'avec Turmoil
    g, p = fresh("Vastitas Borealis")
    assert not any("delegate" in c["bonus"] for c in g.cells.values())
    pole, before = spot(g, "temperature"), g.temperature
    p.res["megacredits"] = 3
    assert pole not in g.spaces_for(p, "land")
    p.res["megacredits"] = 10
    assert pole in g.spaces_for(p, "land")
    put(g, p, pole)
    near = 2 * sum(n["tile"] == "ocean" for n in g.neighbours(pole))
    assert g.temperature == before + 2 and p.tr == 21 and p.res["megacredits"] == 6 + near
    g, p = fresh("Vastitas Borealis", {"turmoil": "rules"})
    reserve = g.turmoil.reserve[0]
    put(g, p, spot(g, "delegate"))
    assert "délégué" in g.pending().title
    g.answer([0])
    assert g.turmoil.reserve[0] == reserve - 1
    # Cimmeria : une colonie pour 5 M€, seulement avec Colonies
    g, p = fresh("Terra Cimmeria")
    assert not any("colony" in c["bonus"] for c in g.cells.values())
    g, p = fresh("Terra Cimmeria", {"colonies": "both"})
    p.res["megacredits"] = 5
    n, hole = g.colony_count(0), spot(g, "colony")
    put(g, p, hole)
    while g.colony_count(0) == n:
        g.answer([0])
    assert g.colony_count(0) == n + 1
    # Amazonis : pistes plus longues, ressource au choix, Vénus de 1 en 1 après 30 %
    g, p = fresh("Amazonis Planitia", {"venus": "both", "colonies": "both"})
    assert len(g.cells) == 91 and g.limits["oceans"][1] == 11
    put(g, p, spot(g, "any"))
    assert "quelle ressource" in g.pending().title
    g.answer([2])
    assert p.res["titanium"] == 1
    g.temperature, g.oxygen, g.venus, p.tr = -14, 6, 14, 20
    hand = len(p.hand)
    g.raise_global(p, "temperature", 1)
    assert p.prod["plants"] == 1
    g.raise_global(p, "oxygen", 1)
    assert len(p.hand) == hand + 1
    g._collect(lambda: g.raise_global(p, "venus", 1))
    g.run()
    assert "colonie" in g.pending().title
    g.answer([0])
    while g.pending():
        g.answer([0] * g.pending().min)
    g.venus, g.temperature = 28, -10
    assert g.steps_left("venus") == 4
    g.raise_global(p, "venus", 9)
    assert g.venus == 33
    g.oxygen = 10
    g.raise_global(p, "oxygen", 1)
    assert g.temperature == -8
    g.temperature, g.oxygen, g.oceans = 8, 14, 9
    assert not g.terraformed()
    g.temperature, g.oxygen, g.oceans = 14, 18, 11
    assert g.terraformed()
    assert Game(["A"], seed=1, map="Amazonis Planitia").last_generation == 13
    # Un jalon sans son extension laisse sa place à un autre
    for name, goal, ext in (("Utopia Planitia", "Pionnier", "colonies"), ("Terra Cimmeria", "Planétologue", "venus"),
                            ("Amazonis Planitia", "Lobbyiste", "turmoil")):
        assert goal not in [m["name"] for m in Game(["A", "B"], seed=5, map=name).milestones]
        assert goal in [m["name"] for m in Game(["A", "B"], seed=5, map=name, ext={ext: "rules"}).milestones]
        assert len({m["counter"] for m in Game(["A", "B"], seed=5, map=name).milestones}) == 5
    # Compteurs
    g, p = fresh("Vastitas Borealis")
    for c in g.cells.values():
        c.update(tile=None, owner=None)
    for key, tile in (("0,0", "city"), ("0,1", "greenery"), ("0,2", "special"), ("4,4", "greenery")):
        g.cells[key].update(tile=tile, owner=0)
    g.cells["4,5"]["tile"] = "ocean"
    values = {k: g.measure(p, k) for k in ("largest_group", "edge_tiles", "inland_tiles", "shore_tiles", "near_special", "special_tiles",
                                           "tile_kinds", "volcanic_tiles", "tiles", "cities")}
    assert values == {"largest_group": 3, "edge_tiles": 3, "inland_tiles": 3, "shore_tiles": 1, "near_special": 1, "special_tiles": 1,
                      "tile_kinds": 3, "volcanic_tiles": 2, "tiles": 4, "cities": 1}, values
    cards = {c["name"]: c for c in load("cartes")}
    p.played = [cards[n] for n in ("Birds", "Tardigrades", "Asteroid", "Ants")]
    p.resources = {"Birds": 2, "Tardigrades": 3}
    p.res.update(steel=1, heat=2)
    assert [g.measure(p, k) for k in ("bio_resources", "resource_kinds", "all_kinds", "played_cards", "cheap_cards")] == [5, 2, 4, 4, 3]
    g.milestones = [next(m for m in goals["milestones"] if m["name"] == "Marchand")]
    p.res = dict.fromkeys(p.res, 3)
    assert not g.can_claim(p, 0)
    p.res["megacredits"] = 11
    assert g.can_claim(p, 0)
    # Les choix qui désignent une carte la montrent
    g.stage = "actions"
    g._collect(lambda: g.add_to_any(p, {"type": None, "count": 1}))
    g.run()
    shown = [o["about"] for o in view.state(g, 0)["decision"]["options"]]
    assert [c["name"] for c in shown] == ["Birds", "Tardigrades", "Ants"] and shown[0]["resources"] == 2 and shown[0]["action"]
    # MarsBot
    for name in ("Utopia Planitia", "Vastitas Borealis", "Terra Cimmeria"):
        Game(["A"], seed=1, map=name, automa="normal")
    try:
        Game(["A"], seed=1, map="Amazonis Planitia", automa="normal")
        raise AssertionError("MarsBot sur Amazonis")
    except ValueError:
        pass


def turmoil_rules():
    from turmoil import EVENTS
    rng = random.Random(4)
    g = Game(["A", "B", "C"], seed=4, prelude=False, ext={"turmoil": "rules"})
    while g.pending():
        choose_randomly(g, rng)
    t, p, q = g.turmoil, g.players[g.active], g.players[(g.active + 1) % 3]
    p.res["megacredits"], p.actions_done = 40, 0
    before = t.reserve[p.index]
    g.act({"type": "delegate", "party": "Kelvinists"})
    assert p.res["megacredits"] == 40 and t.reserve[p.index] == before - 1  # le premier délégué est gratuit
    g.act({"type": "delegate", "party": "Kelvinists"})
    assert p.res["megacredits"] == 35
    for area in t.parties.values():
        area.update(delegates={}, leader=None)
    t.dominant = "Kelvinists"
    for who in (p.index, p.index, q.index):
        t.send(who, "Kelvinists")
    assert t.influence(p) == 2 and t.influence(q) == 1 and t.parties["Kelvinists"]["leader"] == p.index
    # nouveau gouvernement : -1 NT à tous, le chef devient président et gagne 1 NT
    g.stage, t.current = "solar", None
    tr = [x.tr for x in g.players]
    p.prod["heat"], p.res["megacredits"] = 3, 0
    g._collect(t.phase)
    g._collect(g.queue.popleft())
    assert t.ruling == "Kelvinists" and t.chairman == p.index and p.res["megacredits"] == 3
    assert [x.tr - y for x, y in zip(g.players, tr)] == [0 if x is p else -1 for x in g.players]
    # Rouges : 3 M€ par NT, et l'action est refusée si l'on ne peut pas payer
    g.stage, g.active, t.ruling = "actions", p.index, "Reds"
    p.res["megacredits"], p.res["heat"], g.temperature = 16, 0, -30
    assert not g.can_standard(p, "asteroid")
    p.res["megacredits"] = 17
    assert g.can_standard(p, "asteroid")
    g._collect(lambda: g.standard(p, "asteroid"))
    assert p.res["megacredits"] == 0
    for name in EVENTS:  # chaque événement s'applique sans erreur
        for size in (1, 3):
            g = Game(["A", "B", "C"][:size], seed=5, ext=ALL)
            while g.pending():
                choose_randomly(g, rng)
            g.turmoil.current, g.stage = name, "solar"
            g._collect(g.turmoil.phase)
            g.run()
            while g.pending():
                choose_randomly(g, rng)


def automa_rules():
    """MarsBot : points du livret vérifiés un par un."""
    def fresh(**kw):
        g = Game(["A"], seed=8, **{"automa": "normal", **kw})
        rng = random.Random(8)
        while g.pending():
            choose_randomly(g, rng)
        g.automa.res.set(0)
        g.log.clear()
        return g, g.humans[0], g.automa
    g, p, bot = fresh()
    assert not g.solo and p.tr >= 20 and g.active == 0 and len(bot.deck) == 7  # préludes : 3 cartes de plus
    assert not any(c["tile"] for c in g.cells.values() if c["owner"] == -1)  # pas de villes neutres
    assert len(fresh(prelude=False)[2].deck) == 4 and len(fresh(prelude=False, automa="brutal")[2].deck) == 5
    # prendre une ressource retire des M€, et une production fait reculer la piste, dont la case ne sert plus
    bot.res.set(10)
    bot.res["plants"] -= 4
    bot.res["steel"] += 9
    assert bot.money == 6 and set(bot.res.values()) == {6}
    space = bot.track("space")
    space["pos"], g.temperature = 2, -30
    bot.prod.sync()
    bot.advance(space)
    assert (g.temperature, space["pos"], bot.prod["titanium"]) == (-28, 3, 3)
    bot.prod["titanium"] -= 1
    assert space["pos"] == 2
    bot.advance(space)
    assert space["pos"] == 3 and g.temperature == -28
    # bonus de chaleur : 2 M€ ; à 0 °C un océan, ou un échec s'il n'y en a plus ; 8 % d'oxygène, température finie
    bot.res.set(0)
    g.temperature = -26
    g.raise_global(bot, "temperature", 1)
    assert bot.money == 2
    g.temperature, g.oceans, seas = -2, 9, bot.money
    g.raise_global(bot, "temperature", 1)
    assert bot.money == seas + 5
    g.temperature, g.oxygen = 8, 7
    g.raise_global(bot, "oxygen", 1)
    assert bot.money == seas + 10
    # piste au bout, carte sans badge : 5 M€ (3 en facile)
    for level, n in (("normal", 5), ("easy", 3)):
        g, p, bot = fresh(automa=level)
        bot.track("space")["pos"] = 18
        bot.advance(bot.track("space"))
        bot.project({"name": "Vide", "type": "automated", "tags": [], "cost": 1})
        assert bot.money == 2 * n
        t = bot.track("science")
        t["pos"] = 0
        bot.advance(t)  # la case suivante fait avancer encore, sauf en facile
        assert t["pos"] == (2 if n == 5 else 1)
    # placement : forêt près de ses villes et loin de celles du joueur ; 1 M€ par icône, 2 M€ par océan voisin
    g, p, bot = fresh()
    for c in g.cells.values():
        c.update(tile=None, owner=None)
    g.cells["4,4"].update(tile="city", owner=bot.index)
    g.cells["4,6"].update(tile="city", owner=p.index)
    bot.res.set(0)
    assert bot.tile("greenery")
    wood = next(c for c in g.cells.values() if c["tile"] == "greenery")
    assert g.cells["4,4"] in list(g.neighbours(wood)) and g.cells["4,6"] not in list(g.neighbours(wood))
    assert bot.money == len(wood["bonus"]) + 2 * len(bot.near(wood, "ocean"))
    # jalons gratuits, trois au plus ; récompense où il mène ; égalité : 5 points chacun
    g.claimed, g.funded = {}, {}
    for t in bot.tracks:
        t["pos"] = 8
    p.res["megacredits"] = 0
    assert {g.milestones[i]["name"] for i in bot.claimable()} == {"Bâtisseur", "Planificateur"}
    assert bot.claim() and bot.claim() and not bot.claim() and bot.money < 8
    p.prod["megacredits"], p.res["heat"], p.res["energy"], p.prod["heat"] = 0, 5, 5, 5
    assert bot.fund() and g.awards[next(iter(g.funded))]["name"] == "Banquier"
    p.prod["megacredits"] = 16
    assert [g.score(q)["Récompenses"] for q in g.players] == [5, 5]
    # score : M€ convertis, réseau neuronal
    g, p, bot = fresh(prelude=False)
    bot.res.set(17)
    for g.generation, points in ((1, 2), (12, 2), (13, 2), (16, 4), (19, 17)):
        assert bot.points()["M€"] == points, g.generation
    for c in g.cells.values():
        c.update(tile=None, owner=None)
    assert bot.on_neural()
    beside = list(g.neighbours(bot.neural))
    assert len(beside) == 6 and bot.points()["Réseau neuronal"] == 6
    beside[0].update(tile="city", owner=p.index)
    assert bot.points()["Réseau neuronal"] == 5
    # cartes bonus : météores, lobbyistes, surperformance
    p.res["plants"] = 4
    assert bot.on_meteor() and p.res["plants"] == 0 and bot.index in p.attackers
    p.res["plants"] = 2
    assert not bot.on_meteor()
    g.temperature, g.oxygen, g.oceans = -28, 0, 0
    assert bot.on_lobbyists() and g.temperature == -24
    g.temperature, g.oxygen = -18, 7
    tr = bot.tr
    assert bot.on_lobbyists() and g.oxygen == 9 and bot.tr == tr + 3  # 2 oxygène, 1 température
    # difficile : jalon payant au premier tour quand il en remplit trois
    g, p, bot = fresh(automa="hard")
    for t in bot.tracks:
        t["pos"] = 8
    bot.tr, bot.fresh, bot.deck = 35, True, []
    bot.deck = [{"name": "Vide", "type": "automated", "tags": [], "cost": 1, "victoryPoints": 1}]
    bot.res.set(8)
    bot.take_turn()
    assert len(g.claimed) == 1 and bot.money == 5 and bot.points()["Cartes"] == 1
    # limite de générations
    g, p, bot = fresh(prelude=False)
    g.generation, g.stage = 19, "production"
    g.run()
    assert g.over and g.lost
    for ext in ({"venus": "both"}, {"colonies": "rules"}, {"turmoil": "rules"}):
        try:
            Game(["A"], ext=ext, automa="normal")
        except ValueError:
            continue
        raise AssertionError("mécanique acceptée contre MarsBot")


def homemade_cards():
    """Cartes inédites (1.19), et l'océan d'Aquifer Turbines dans les nouvelles parties seulement."""
    on = {"inedites": "cards"}
    new = {c["name"]: c for c in load("inedites")}
    assert len(new) == 11 and not set(new) & {c["name"] for f in ("cartes", "extensions", "corporations", "preludes", "prelude2") for c in load(f)}

    for ext, players, corps, preludes, projects in ((on, ["A", "B"], 2, 3, 6), (on, ["A"], 1, 3, 5), ({}, ["A", "B"], 0, 0, 0)):
        solo = len(players) == 1
        found = [sum(c["name"] in new for c in cards) for cards in (
            starters("corporation", ext, 9, None, solo), starters("prelude", ext, 9, None, solo), extension_cards(ext, 9, True, solo))]
        assert found == [corps, preludes, projects], (ext, players, found)

    def fresh(played=(), players=("A", "B", "C"), **kw):
        g = Game(list(players), seed=1, ext=on, **kw)
        while g.pending():
            choose_randomly(g, random.Random(1))
        p = g.players[g.active]
        for q in g.humans:
            q.played, q.first_actions, q.used, q.resources, q.hand = [], [], set(), {}, []
            q.res.update(dict.fromkeys(q.res, 0))
            for r in q.prod:
                q.prod[r] = 0
            q.passed, q.tr = False, 20
        p.played = [new[n] for n in played]
        return g, p
    # Bourse d'Olympe : moitié du coût, 8 M€ au plus, une fois par génération
    g, p = fresh(["Bourse d'Olympe"])
    act = {"type": "card", "name": "Bourse d'Olympe"}
    assert act not in g.turn_actions()
    for cost, won in ((41, 8), (9, 4), (0, 0)):
        p.hand, p.used, p.res["megacredits"] = [dict(new["Raffinerie de titane"], cost=cost)], set(), 0
        g.active, p.actions_done = p.index, 0
        g.act(act)
        g.answer([0])
        assert (p.res["megacredits"], p.hand, act in g.turn_actions()) == (won, [], False), (cost, p.res)
    # Syndicat des huit heures : seulement le premier à passer
    for early, won in ((False, 3), (True, 0)):
        g, p = fresh(["Syndicat des huit heures"])
        g.players[p.index - 1].passed = early
        g.act({"type": "pass"})
        assert (p.res["megacredits"], len(p.hand)) == (won, bool(won))
    # Préludes
    g, p = fresh()
    g.play_prelude(p, new["Dernier convoi"])
    g.run()
    assert (p.res["megacredits"], p.tr) == (34, 18), (p.res, p.tr, g.stage)
    g, p = fresh()
    g.play_prelude(p, new["Pari des pionniers"])
    g.run()
    assert (p.prod["megacredits"], p.prod["titanium"], p.prod["heat"], len(p.hand)) == (-4, 2, 1, 3)
    g, p = fresh()
    g.play_prelude(p, new["Caisson d'hibernation"])
    g.run()
    for left, won in ((3, 8), (2, 8), (1, 8), (0, 8), (0, 0)):
        before = p.res["megacredits"]
        g.production()
        assert (p.res["megacredits"] - before, p.resources["Caisson d'hibernation"]) == (p.tr + won, left)
    # Colloque : 2 cartes pour soi, 1 pour chaque adversaire
    g, p = fresh()
    p.hand, p.res["megacredits"] = [new["Colloque interplanétaire"]], 18
    g.act({"type": "play", "index": 0})
    assert [len(q.hand) for q in g.players if q is not p] == [1, 1] and (len(p.hand), p.tr) == (2, 22)
    # Sanctuaire : jouable à -14 °C au plus, actif jusqu'à -10 °C
    g, p = fresh(["Sanctuaire boréal"])
    act = {"type": "card", "name": "Sanctuaire boréal"}
    for t, play_it, use in ((-14, True, True), (-12, False, True), (-10, False, True), (-8, False, False)):
        g.temperature = t
        assert (g.requirement_ok(p, new["Sanctuaire boréal"]), act in g.turn_actions()) == (play_it, use), t
    g.temperature = -10
    points = g.score(p)["total"]
    g.act(act)
    assert p.resources["Sanctuaire boréal"] == 1 and g.score(p)["total"] == points + 1
    # Presse d'opposition : jalon ou récompense d'un adversaire, pas les siens
    g, p = fresh(["Presse d'opposition"])
    q = g.players[p.index - 1]
    q.res["megacredits"] = p.res["megacredits"] = 40
    g.claim(q, 0)
    g.fund_award(q, 0)
    assert p.res["megacredits"] == 50
    g.fund_award(p, 1)
    assert p.res["megacredits"] == 50 - 14
    g = Game(["A"], seed=2, ext=on, automa="normal")
    p = g.humans[0]
    p.played, money = [new["Presse d'opposition"]], p.res["megacredits"]
    g.automa.strength = lambda counter: 99
    assert g.automa.fund() and p.res["megacredits"] == money + 5
    # Aquifer Turbines
    turbines = next(c for c in load("preludes") if c["name"] == "Aquifer Turbines")
    for rules, ocean in ((8, False), (9, True)):
        assert ("ocean" in next(c for c in starters("prelude", {}, rules) if c["name"] == "Aquifer Turbines")["behavior"]) == ocean
    g, p = fresh()
    p.res["megacredits"], before = 3, g.oceans
    g.play_prelude(p, turbines)
    g.run()
    while g.pending():
        choose_randomly(g, random.Random(1))
    assert g.oceans == before + 1 and p.prod["energy"] == 2 and p.tr == 21


if __name__ == "__main__":
    homemade_cards()
    automa_rules()
    prelude2_rules()
    hidden_scores()
    shown_on_cards()
    payments()
    forecasts()
    test_mode()
    new_maps()
    table_rules()
    turmoil_rules()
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
                        map=MAPS[seed % 7],
                        goals="random" if seed % 4 == 1 else "map", ext=EXTENSIONS[seed % 11 % 7])
        for p in g.players:
            g.score(p)
            played |= {c["name"] for c in p.played}
    wins = 0
    for seed in range(n):
        g = random_game(seed, ["A"], prelude=seed % 5 != 0, map=MAPS[seed % 6],
                        goals="random" if seed % 4 == 1 else "map", automa=("easy", "normal", "hard", "brutal")[seed % 4],
                        ext=({}, {"venus": "cards", "colonies": "cards", "promo": "cards", "prelude2": "cards", "inedites": "cards"})[seed % 2])
        wins += not g.lost and g.score(g.humans[0])["total"] > g.score(g.automa)["total"]
    print(f"{n} parties contre MarsBot terminées, {wins} gagnées en jouant au hasard")
    if n >= 100:
        every = {c["name"] for c in load("extensions")}
        extra = {c["name"] for c in load("prelude2")}
        assert {c["name"] for c in load("inedites")} <= played
        assert len(extra & played) > .8 * len(extra), sorted(extra - played)
        assert len(every & played) > .8 * len(every), sorted(every - played)
    print(f"{n} parties aléatoires terminées, {len(played)} cartes différentes jouées")

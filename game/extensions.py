"""Cartes des extensions dont les règles ne tiennent pas dans extensions.json.

S'ajoute aux tables de special.py ; le moteur appelle aussi on_tile, on_resource et on_card_played.
"""
from special import ACTIONS, PLAY, adjacent, can, copyable, gain, options_resources, play, steal


def fixed(n):
    return lambda g, p, c: n


# ------------------------------------------------------------ réactions
def on_card_played(g, owner, card):
    tags = card.get("tags", [])
    project = card["type"] in ("automated", "active", "event")
    for t in g.colony_tiles:  # Titan, Encelade et Miranda s'activent avec la première carte adaptée
        if card.get("resourceType") and special_resource(t) == card["resourceType"]:
            t["active"] = True
    for name, tag in (("Venusian Animals", "science"), ("Carbon Nanosystems", "science"), ("Martian Zoo", "earth")):
        if owner.has(name) and tags.count(tag):
            g.add_resource(owner, name, tags.count(tag))
    prelude2_reactions(g, owner, card, tags)
    if owner.has("GMO Contract"):
        owner.res["megacredits"] += 2 * sum(t in ("plant", "animal", "microbe") for t in tags)
    if project and card.get("cost", 0) >= 20:
        if owner.has("Advertising"):
            owner.prod["megacredits"] += 1
        if owner.has("Spin-off Department"):
            owner.hand += g.draw(1)
    if card["type"] == "event" and "space" in tags:
        for q in g.players:
            if q.has("Solar Logistics"):
                q.hand += g.draw(1)


def special_resource(tile):
    from engine import COLONIES
    return COLONIES[tile["name"]].get("resource")


def on_resource(g, p, name, n):
    kind = next((c.get("resourceType") for c in p.played if c["name"] == name), None)
    if kind == "Microbe" and p.has("Topsoil Contract"):
        p.res["megacredits"] += n
    if kind == "Animal" and p.has("Meat Industry"):
        p.res["megacredits"] += 2 * n
    if name == "Main Belt Asteroids":
        p.res["titanium"] += n
    if name == "Vermin" and p.resources[name] >= 10:
        g.vermin = True


def on_tile(g, active, cell, tile):
    for q in g.players:
        if tile in ("city", "capital"):
            for name in ("Hospitals", "Vermin"):
                if q.has(name):
                    g.add_resource(q, name, 1)
        if tile == "ocean" and q.has("Neptunian Power Consultants"):
            g.later(neptunian, g, q)


def neptunian(g, p):
    if g.payment(p, 5, steel=True) is None:
        return

    def buy():
        g.pay(p, 5, steel=True)
        p.prod["energy"] += 1
        g.add_resource(p, "Neptunian Power Consultants", 1)
    g.choose(p, "Neptunian Power Consultants : payer 5 M€ (acier accepté) ?",
             [("Production énergie +1 et 1 ressource ici", buy), ("Non", lambda: None)], auto=False)


def add_choice(g, p, title, cards, n):
    """Ajoute n ressources à l'une de ces cartes."""
    g.choose(p, title, [(f"+{n} sur {c['name']}", lambda c=c: g.add_resource(p, c["name"], n), c, p) for c in cards])


# ------------------------------------------------------------ Vénus
@play("Air-Scrapping Expedition")
def scrapping(g, p, card):
    add_choice(g, p, card["name"], g.holders(p, "Floater", tag="venus"), 3)


@play("Atmoscoop")
def atmoscoop(g, p, card):
    g.choose(p, card["name"], [(label, lambda k=k: g.raise_global(p, k, 2))
                               for k, label in (("temperature", "Température +4 °C"), ("venus", "Vénus +4 %"))
                               if g.steps_left(k)])


@play("Comet for Venus")
def comet(g, p, card):
    options = [(f"{q.name} : -{min(4, q.res['megacredits'])} M€", lambda q=q: steal(g, p, q, "megacredits", 4, False))
               for q in g.players if q is not p and q.tags("venus") and q.res["megacredits"]]
    if options:
        g.choose(p, card["name"], options + [("Ne rien retirer", lambda: None)])


@play("Freyja Biodomes", "Venusian Plants")
def venus_life(g, p, card):
    cards = g.holders(p, "Microbe", tag="venus") + g.holders(p, "Animal", tag="venus")
    add_choice(g, p, card["name"], cards, 2 if card["name"] == "Freyja Biodomes" else 1)


@play("Io Sulphur Research")
def sulphur_research(g, p, card):
    p.hand += g.draw(3 if p.tags("venus", wild=True) >= 3 else 1)


@can("Sponsored Academies")
def can_academies(g, p, card):
    return sum(c is not card for c in p.hand) >= 1


@play("Sponsored Academies")
def academies(g, p, card):
    def draw():
        p.hand += g.draw(3)
        for q in g.players:
            if q is not p and not q.bot:
                q.hand += g.draw(1)
    g.later(g.discard_cards, p, 1)
    g.later(draw)


@can("Stratospheric Birds", "Air Raid")
def has_floater(g, p, card):
    if card["name"] == "Air Raid" and not g.solo and not any(q.res["megacredits"] for q in g.players if q is not p):
        return False
    return g.floaters(p) > 0


def lose_floater(g, p):
    g.choose(p, "Retirer 1 flotteur de quelle carte ?",
             [(c["name"], lambda c=c: g.add_resource(p, c["name"], -1), c, p) for c in g.holders(p, "Floater", 1)])


@play("Stratospheric Birds")
def birds(g, p, card):
    lose_floater(g, p)


def sulphur_bacteria(g, p, card):
    name = card["name"]

    def eat(n):
        g.add_resource(p, name, -n)
        p.res["megacredits"] += 3 * n
    g.choose(p, name, [("+1 microbe ici", lambda: g.add_resource(p, name, 1))]
             + [(f"Retirer {n} : +{3 * n} M€", lambda n=n: eat(n)) for n in range(1, p.card_resources(card) + 1)])


ACTIONS["Sulphur-Eating Bacteria"] = (fixed(True), sulphur_bacteria)


# ------------------------------------------------------------ Colonies
@play("Air Raid")
def air_raid(g, p, card):
    lose_floater(g, p)
    if g.solo:
        p.res["megacredits"] += 5
        return
    g.later(g.choose, p, "Voler 5 M€ à qui ?",
            [(f"{q.name} : {min(5, q.res['megacredits'])} M€", lambda q=q: steal(g, p, q, "megacredits", 5, True))
             for q in g.players if q is not p and q.res["megacredits"]])


@play("Community Services")
def community(g, p, card):
    p.prod["megacredits"] += sum(not c.get("tags") and c["type"] not in ("event", "corporation") for c in p.played)


@play("Conscription")
def conscription(g, p, card):
    p.next_discount = 16


@play("Ecology Research")
def ecology(g, p, card):
    g.later(g.add_to_any, p, {"type": "Animal", "count": 1})
    g.later(g.add_to_any, p, {"type": "Microbe", "count": 2})


def jovian_floaters(g, p, n):
    add_choice(g, p, f"Ajouter {n} flotteur(s) à une carte à badge jovien", g.holders(p, "Floater", tag="jovian"), n)


def station(g, p, card):
    here = min(4, p.card_resources(card))
    g.choose(p, card["name"], [("+1 flotteur sur une carte à badge jovien", lambda: jovian_floaters(g, p, 1))]
             + ([(f"Gagner {here} M€", gain(p, "megacredits", here))] if here else []))


ACTIONS["Jupiter Floating Station"] = (fixed(True), station)
ACTIONS["Titan Floating Launch-pad"] = (fixed(True), lambda g, p, c: jovian_floaters(g, p, 1))
ACTIONS["Martian Zoo"] = (lambda g, p, c: p.card_resources(c) > 0,
                          lambda g, p, c: gain(p, "megacredits", p.card_resources(c))())


def shuttles(g, p, card):
    def convert(n):
        g.add_resource(p, card["name"], -n)
        p.res["titanium"] += n
    g.choose(p, card["name"], [("+2 flotteurs sur une carte à badge jovien", lambda: jovian_floaters(g, p, 2))]
             + [(f"Retirer {n} : +{n} titane", lambda n=n: convert(n)) for n in range(1, p.card_resources(card) + 1)])


ACTIONS["Titan Shuttles"] = (fixed(True), shuttles)


def market_pairs(g):
    active = [t for t in g.colony_tiles if t["active"]]
    return [(a, b) for a in active if a["track"] < 6 for b in active if b is not a and b["track"] > len(b["owners"])]


@can("Market Manipulation")
def can_market(g, p, card):
    return bool(market_pairs(g))


@play("Market Manipulation")
def market(g, p, card):
    def move(a, b):
        a["track"] += 1
        b["track"] -= 1
    g.choose(p, card["name"], [(f"{a['name']} +1, {b['name']} -1", lambda a=a, b=b: move(a, b))
                               for a, b in market_pairs(g)])


def refuge_tiles(g, p):
    """Avec -4 M€ de production ou moins, il faut choisir la Lune, qui en rend 2."""
    tiles = [t["name"] for t in g.open_colonies(p)]
    return [n for n in tiles if n == "Lune"] if p.prod["megacredits"] <= -4 else tiles


@can("Minority Refuge", "Pioneer Settlement")
def can_refuge(g, p, card):
    return bool(refuge_tiles(g, p))


@play("Minority Refuge", "Pioneer Settlement")
def refuge(g, p, card):
    g.build_colony(p, only=refuge_tiles(g, p))
    g.later(lambda: p.prod.update(megacredits=max(-5, p.prod["megacredits"] - 2)))


@play("Productive Outpost")
def outpost(g, p, card):
    from engine import COLONIES
    for t in g.colony_tiles:
        for owner in t["owners"]:
            if owner == p.index:
                g.colony_gain(p, t, *COLONIES[t["name"]]["owner"])


@play("Quantum Communications")
def quantum(g, p, card):
    p.prod["megacredits"] += g.colony_count()


# ------------------------------------------------------------ Prélude 2
def sell_for_two(g, p, card):
    def then(sel):
        for o in sel:
            p.hand.remove(o["card"])
            g.discard.append(o["card"])
        p.res["megacredits"] += 2 * len(sel)
    g.ask(p, "Défaussez des cartes (2 M€ chacune)", [{"card": c} for c in p.hand], then, 1, len(p.hand), kind="cards")


ACTIONS["Ceres Tech Market"] = (lambda g, p, c: bool(p.hand), sell_for_two)


@play("L1 Trade Terminal")
def terminal(g, p, card):
    cards = g.holders(p, None, 1, any_type=True)
    g.ask(p, "Ajoutez 1 ressource à 3 cartes au plus", [{"card": c} for c in cards],
          lambda sel: [g.add_resource(p, o["card"]["name"], 1) for o in sel], 0, 3, kind="cards")


@play("Cloud Tourism")
def tourism(g, p, card):
    earth, venus, wild = p.tags("earth"), p.tags("venus"), p.tags("wild")
    p.prod["megacredits"] += min((earth + venus + wild) // 2, earth + wild, venus + wild)


def survey(g, p, card):
    cards = g.draw(2)
    g.note(f"{card['name']} révèle {', '.join(c['name'] for c in cards)}", p)
    p.hand += [c for c in cards if "venus" in c["tags"]]
    rest = [c for c in cards if "venus" not in c["tags"]]

    def buy(sel):
        for o in sel:
            g.pay(p, 3)
            p.hand.append(o["card"])
        g.discard += [c for c in rest if all(o["card"] is not c for o in sel)]
    g.ask(p, "Acheter ces cartes (3 M€ chacune) ?", [{"card": c} for c in rest], buy, 0,
          min(len(rest), g.money(p) // 3), kind="cards")


ACTIONS["Venus Orbital Survey"] = (lambda g, p, c: len(g.deck) + len(g.discard) >= 2, survey)


def shuttle_cost(p):
    return max(0, 12 - p.tags("venus", wild=True))


ACTIONS["Venus Shuttles"] = (lambda g, p, c: g.steps_left("venus") and g.money(p) >= shuttle_cost(p)
                            and g.can_afford_tr(p, 2 if g.tracks["venus"].get(g.venus + 2) == "tr" else 1, shuttle_cost(p)),
                             lambda g, p, c: (g.pay(p, shuttle_cost(p)), g.raise_global(p, "venus", 1)))


@can("Unexpected Application")
def can_application(g, p, card):
    return sum(c is not card for c in p.hand) >= 1


@play("Unexpected Application")
def application(g, p, card):
    g.discard_cards(p, 1)


# ------------------------------------------------------------ promo
@play("Interplanetary Trade")
def interplanetary(g, p, card):
    found = {t for c in p.played if c["type"] != "event" for t in c.get("tags", [])} - {"wild"}
    p.prod["megacredits"] += min(10, len(found) + p.tags("wild"))


def reusable(g, p):
    return [c for c in p.played if c["name"] in p.used and ("action" in c or c["name"] in ACTIONS) and g.can_action(p, c)]


@can("Project Inspection")
def can_inspect(g, p, card):
    return bool(reusable(g, p))


@play("Project Inspection")
def inspect(g, p, card):
    g.choose(p, "Refaire quelle action ?", [(c["name"], lambda c=c: g.use_card(p, c["name"]), c, p) for c in reusable(g, p)])


def hitech(g, p, card):
    def spend(n):
        p.res["energy"] -= n
        g.draw_to_hand(p, {"count": n, "keep": 1})
    g.choose(p, "Combien d'énergie dépenser (autant de cartes piochées, 1 gardée) ?",
             [(str(n), lambda n=n: spend(n)) for n in range(1, min(p.res["energy"], len(g.deck) + len(g.discard)) + 1)])


ACTIONS["Hi-Tech Lab"] = (lambda g, p, c: p.res["energy"] > 0 and bool(g.deck or g.discard), hitech)


def energy_market(g, p, card):
    def buy(n):
        g.pay(p, 2 * n)
        p.res["energy"] += n

    def sell():
        p.prod["energy"] -= 1
        p.res["megacredits"] += 8
    g.choose(p, card["name"], ([("Production énergie -1 : +8 M€", sell)] if p.prod["energy"] else [])
             + [(f"{2 * n} M€ : +{n} énergie", lambda n=n: buy(n)) for n in range(1, min(20, g.money(p) // 2) + 1)])


ACTIONS["Energy Market"] = (lambda g, p, c: g.money(p) >= 2 or p.prod["energy"] > 0, energy_market)


@can("Law Suit")
def can_sue(g, p, card):
    return bool(p.attackers)


@play("Law Suit")
def sue(g, p, card):
    def then(q):
        steal(g, p, q, "megacredits", 3, True)
        p.played.remove(card)  # la carte et son -1 PV vont chez l'adversaire
        q.played.append(card)
    g.choose(p, "Poursuivre qui (3 M€) ?", [(g.players[i].name, lambda i=i: then(g.players[i])) for i in sorted(p.attackers)])


def asteroid_rights(g, p, card):
    def use(res, prod):
        g.add_resource(p, card["name"], -1)
        (p.prod if prod else p.res)[res] += 1 if prod else 2

    def add(c):
        g.pay(p, 1)
        g.add_resource(p, c["name"], 1)
    options = [("Retirer 1 astéroïde : production M€ +1", lambda: use("megacredits", True)),
               ("Retirer 1 astéroïde : +2 titane", lambda: use("titanium", False))] if p.card_resources(card) else []
    if g.money(p) >= 1:
        options += [(f"1 M€ : +1 astéroïde sur {c['name']}", lambda c=c: add(c), c, p) for c in g.holders(p, "Asteroid")]
    g.choose(p, card["name"], options)


ACTIONS["Asteroid Rights"] = (lambda g, p, c: g.money(p) >= 1 or p.card_resources(c) > 0, asteroid_rights)


@play("Crash Site Cleanup")
def cleanup(g, p, card):
    g.choose(p, card["name"], [("Gagner 1 titane", gain(p, "titanium", 1)), ("Gagner 2 acier", gain(p, "steel", 2))])


ACTIONS["Mohole Lake"] = (
    lambda g, p, c: bool(g.holders(p, "Microbe") + g.holders(p, "Animal")),
    lambda g, p, c: g.choose(p, c["name"], options_resources(g, p, "Microbe", 1) + options_resources(g, p, "Animal", 1)))


def deflection(g, p, card):
    for found in g.draw(1):
        space = "space" in found["tags"]
        g.note(f"{card['name']} révèle {found['name']}" + (" : +1 astéroïde" if space else ""), p)
        if space:
            g.add_resource(p, card["name"], 1)
        g.discard.append(found)


ACTIONS["Asteroid Deflection System"] = (lambda g, p, c: bool(g.deck or g.discard), deflection)


@can("Potatoes")
def can_potatoes(g, p, card):
    return p.res["plants"] + p.has("Viral Enhancers") >= 2


@play("Potatoes")
def potatoes(g, p, card):
    g.later(lambda: p.res.update(plants=max(0, p.res["plants"] - 2)))


def dam_spaces(g, p):
    return [c for c in g.spaces_for(p, "land") if adjacent(g, c, ("ocean",))]


@can("Great Dam (promo)")
def can_dam(g, p, card):
    return bool(dam_spaces(g, p))


@play("Great Dam (promo)")
def dam(g, p, card):
    g.place(p, "special", dam_spaces(g, p), f"Posez la tuile de {card['name']}", lambda c: c.update(card=card["name"]))


ACTIONS["Saturn Surfing"] = (
    lambda g, p, c: p.card_resources(c) > 0,
    lambda g, p, c: (gain(p, "megacredits", min(5, p.card_resources(c)))(), g.add_resource(p, c["name"], -1)))


def old_events(p):
    return [c for c in p.played if c["type"] == "event" and "tile" not in c.get("behavior", {})]


@can("Astra Mechanica")
def can_astra(g, p, card):
    return len(old_events(p)) >= 2


@play("Astra Mechanica")
def astra(g, p, card):
    def then(sel):
        for o in sel:
            p.played.remove(o["card"])
            p.hand.append(o["card"])
    g.ask(p, "Reprenez 2 événements en main", [{"card": c} for c in old_events(p)], then, 2, 2, kind="cards")


def free_cities(g):
    return [c for c in g.cells.values() if c["tile"] in ("city", "capital") and not c.get("cathedral")]


def cathedral(g, p, card):
    g.pay(p, 5, steel=True)

    def build(sel):
        cell = g.cells[sel[0]["space"]]
        cell["cathedral"] = True
        if cell["owner"] is None or cell["owner"] < 0:
            return
        q = g.players[cell["owner"]]
        if q.bot:
            return

        def buy():
            g.pay(q, 2)
            q.hand += g.draw(1)
        if g.money(q) >= 2:
            g.choose(q, "Une cathédrale dans votre ville : payer 2 M€ pour piocher 1 carte ?",
                     [("Payer 2 M€", buy), ("Non", lambda: None)], auto=False)
    g.ask(p, "Dans quelle ville bâtir la cathédrale ?", [{"space": c["id"]} for c in free_cities(g)], build, kind="space")


ACTIONS["St. Joseph of Cupertino Mission"] = (
    lambda g, p, c: bool(free_cities(g)) and g.payment(p, 5, steel=True) is not None, cathedral)


@can("Cyberia Systems")
def can_cyberia(g, p, card):
    return len(copyable(g, p)) >= 2


@play("Cyberia Systems")
def cyberia(g, p, card):
    def pick(skip):
        options = [(c["name"], lambda c=c, b=b: copy(c, b, skip), c, p) for c, b in copyable(g, p, skip)]
        if options:
            g.choose(p, "Copier la production de quelle carte ?", options + [("Terminer", lambda: None)], auto=False)

    def copy(c, b, skip):
        g.apply_behavior(p, c, b)
        if len(skip) == 1:
            g.later(pick, skip + [c["name"]])
    g.later(pick, [card["name"]])


@play("Hermetic Order of Mars")
def hermetic(g, p, card):
    mine = [c for c in g.cells.values() if c["owner"] == p.index and c["tile"]]
    p.res["megacredits"] += len({n["id"] for c in mine for n in g.neighbours(c) if n["tile"] is None})


def own_forests(g, p):
    return [c for c in g.cells.values() if c["tile"] == "greenery" and c["owner"] == p.index]


@can("Kaguya Tech")
def can_kaguya(g, p, card):
    return bool(own_forests(g, p))


@play("Kaguya Tech")
def kaguya(g, p, card):
    g.place_city(p, own_forests(g, p), "Quelle forêt remplacer par une ville ?")


def nomad_moves(g, p):
    here = next((c for c in g.cells.values() if c.get("nomads")), None)
    free = {c["id"] for c in g.spaces_for(p, "land") if c["claimed"] is None}
    return [n for n in g.neighbours(here) if n["id"] in free] if here else []


@can("Mars Nomads")
def can_nomads(g, p, card):
    return any(c["claimed"] is None for c in g.spaces_for(p, "land"))


@play("Mars Nomads")
def nomads(g, p, card):
    spaces = [c for c in g.spaces_for(p, "land") if c["claimed"] is None]
    g.ask(p, "Placez les nomades sur une case libre", [{"space": c["id"]} for c in spaces],
          lambda sel: g.cells[sel[0]["space"]].update(nomads=True), kind="space")


def move_nomads(g, p, card):
    def then(sel):
        for c in g.cells.values():
            c.pop("nomads", None)
        cell = g.cells[sel[0]["space"]]
        cell["nomads"] = True
        g.cell_bonus(p, cell)
    g.ask(p, "Où vont les nomades ?", [{"space": c["id"]} for c in nomad_moves(g, p)], then, kind="space")


ACTIONS["Mars Nomads"] = (lambda g, p, c: bool(nomad_moves(g, p)), move_nomads)
ACTIONS["Red Ships"] = (fixed(True), lambda g, p, c: gain(p, "megacredits", sum(
    x["tile"] in ("city", "capital", "special") and bool(adjacent(g, x, ("ocean",))) for x in g.cells.values()))())


def teslaract(g, p, card):
    p.prod["energy"] -= 1
    p.prod["plants"] += 1


ACTIONS["Teslaract"] = (lambda g, p, c: p.prod["energy"] > 0, teslaract)


@can("Soil Enrichment")
def can_enrich(g, p, card):
    return bool(g.holders(p, "Microbe", 1))


@play("Soil Enrichment")
def enrich(g, p, card):
    g.choose(p, "Retirer 1 microbe de quelle carte ?",
             [(c["name"], lambda c=c: (g.add_resource(p, c["name"], -1), gain(p, "plants", 5)()), c, p)
              for c in g.holders(p, "Microbe", 1)])


@play("Public Plans")
def plans(g, p, card):
    def show(sel):
        if sel:
            g.note(f"{p.name} révèle {', '.join(o['card']['name'] for o in sel)}", p)
        p.res["megacredits"] += len(sel)
    g.ask(p, "Révélez des cartes de votre main (1 M€ chacune)", [{"card": c} for c in p.hand], show, 0, len(p.hand),
          kind="cards")


@can("Shipment to Earth")
def can_ship(g, p, card):
    return p.res["plants"] >= 3 and p.res["steel"] >= 3


@play("Shipment to Earth")
def ship(g, p, card):
    p.res["plants"] = max(0, p.res["plants"] - 3)
    p.res["steel"] = max(0, p.res["steel"] - 3)


# ------------------------------------------------------------ Prélude 2 : corporations et préludes (data/prelude2.json)
STOCK = {"megacredits": "1 M€", "steel": "1 acier", "titanium": "1 titane", "plants": "1 plante", "energy": "1 énergie",
         "heat": "1 chaleur"}


def prelude2_reactions(g, p, card, tags):
    count = len([t for t in tags if t != "wild"]) + (card["type"] == "event")
    bio = sum(t in ("plant", "microbe", "animal") for t in tags)
    if p.has("Palladin Shipping") and card["type"] == "event" and "space" in tags:
        p.res["titanium"] += 1
    if p.has("Sagitta Frontier Services"):
        p.res["megacredits"] += {0: 4, 1: 1}.get(count, 0)
    if p.has("Spire") and len(tags) + (card["type"] == "event") >= 2:
        g.add_resource(p, "Spire", 1)
    if p.has("Soil Bacteria"):
        p.res["plants"] += tags.count("plant") + tags.count("microbe")
    if p.has("Ecotec"):
        for _ in range(bio):
            g.later(lambda: g.choose(p, "Ecotec", [("Gagner 1 plante", gain(p, "plants", 1))]
                                     + options_resources(g, p, "Microbe", 1)))


def any_stock(g, p, n=1):
    g.choose(p, "Quelle ressource gagner ?",
             [(t.replace("1", str(n), 1), gain(p, r, n)) for r, t in STOCK.items()])


@play("Sagitta Frontier Services")
def sagitta(g, p, card):
    p.hand += g.draw_matching(1, test=lambda c: not c["tags"] and c["type"] != "event")


@play("Nobel Prize")
def nobel(g, p, card):
    p.hand += g.draw_matching(2, test=lambda c: bool(c.get("requirements")))


@play("Focused Organization")
def focused_start(g, p, card):
    any_stock(g, p)


def focused(g, p, card):
    def spend(r):
        p.res[r] -= 1
    g.choose(p, "Dépenser quelle ressource ?", [(STOCK[r], lambda r=r: spend(r)) for r in STOCK if p.res[r] > 0])
    g.later(g.discard_cards, p, 1)
    g.later(lambda: p.hand.extend(g.draw(1)))
    g.later(any_stock, g, p)


ACTIONS["Focused Organization"] = (lambda g, p, c: bool(p.hand) and any(p.res.values()), focused)


@play("Industrial Complex")
def complex_(g, p, card):
    for r in p.prod:
        p.prod[r] = max(1, p.prod[r])


@can("Project Eden")
def can_eden(g, p, card):
    return len(p.hand) >= 3


@play("Project Eden")
def eden(g, p, card, done=()):
    """Un océan, une ville, une forêt et 3 cartes défaussées, dans l'ordre voulu."""
    steps = {"Poser un océan": lambda: g.place_ocean(p), "Poser une ville": lambda: g.place_city(p),
             "Poser une forêt": lambda: g.place_greenery(p), "Défausser 3 cartes": lambda: g.discard_cards(p, 3)}

    def do(name):
        g.later(steps[name])
        g.later(eden, g, p, card, (*done, name))
    g.choose(p, "Project Eden : que faire maintenant ?",
             [(n, lambda n=n: do(n)) for n in steps if n not in done and (n != "Poser un océan" or g.steps_left("oceans"))])


def rivals(g, p):
    return [q for q in g.players if q is not p]


@can("Recession")
def can_recession(g, p, card):
    return all(q.prod["megacredits"] > -5 for q in rivals(g, p))


@play("Recession")
def recession(g, p, card):
    for q in rivals(g, p):
        g.attacked(p, q)
        g.note(f"{q.name} subit Recession", q, "attack")
        q.res["megacredits"] = max(0, q.res["megacredits"] - 5)
        q.prod["megacredits"] -= 1


def filled(g, p, skip):
    return [c for c in g.holders(p, None, 1, any_type=True) if c["name"] != skip]


def applied(g, p, card):
    g.add_resource(p, card["name"], -1)
    g.choose(p, card["name"], [("Gagner " + t, gain(p, r, 1)) for r, t in STOCK.items()]
             + [(f"+1 sur {c['name']}", lambda c=c: g.add_resource(p, c["name"], 1), c, p) for c in filled(g, p, card["name"])])


ACTIONS["Applied Science"] = (lambda g, p, c: p.card_resources(c) > 0, applied)


def trade_hub(g, p, card):
    def convert(n):
        g.add_resource(p, card["name"], -n)
        g.later(any_stock, g, p, n)
    g.choose(p, card["name"], options_resources(g, p, "Floater", 2)
             + [(f"Retirer {n} flotteur(s) : {n} ressource(s) au choix", lambda n=n: convert(n))
                for n in range(1, p.card_resources(card) + 1)])


ACTIONS["Floating Trade Hub"] = (fixed(True), trade_hub)


def directors(g, p, card):
    drawn = g.prelude_deck.pop()

    def then(sel):
        if not sel:
            g.prelude_deck.insert(0, drawn)  # défaussé : il ne reviendra qu'en dernier
            return
        g.pay(p, 12)
        g.add_resource(p, card["name"], -1)
        g.later(g.play_prelude, p, drawn)
    g.ask(p, "Board of Directors : jouer ce prélude pour 12 M€ et 1 directeur ?", [{"card": drawn}], then,
          0, 1 if g.money(p) >= 12 else 0, kind="cards")


ACTIONS["Board of Directors"] = (lambda g, p, c: p.card_resources(c) > 0 and bool(g.prelude_deck), directors)
ACTIONS["World Government Advisor"] = (
    lambda g, p, c: any(g.can_progress(k) for k in ("temperature", "oxygen", "oceans", "venus")),
    lambda g, p, c: g.world_government(p))


# Préludes liés à Vénus, Colonies et Turmoil
FLOATER_CARDS = {  # cartes qui montrent un flotteur sans en porter
    "Aerosport Tournament", "Air-Scrapping Expedition", "Atmoscoop", "Hydrogen to Venus", "Stratospheric Birds", "Airliners",
    "Air Raid", "Floater Leasing", "Floater Prototypes", "Floater Technology", "Nitrogen from Titan", "GHG Shipment",
    "Stratospheric Expedition", "Venus Shuttles"}


@play("Atmospheric Enhancers")
def enhancers(g, p, card):
    p.hand += g.draw_matching(2, test=lambda c: c["name"] in FLOATER_CARDS or c.get("resourceType") == "Floater")


@play("Planetary Alliance")
def alliance(g, p, card):
    p.hand += g.draw_matching(1, "jovian") + g.draw_matching(1, "venus")


@can("Early Colonization")
def can_settle(g, p, card):
    return bool(g.open_colonies(p))


@play("Early Colonization")
def settle(g, p, card):
    for t in g.colony_tiles:
        if t["active"]:
            t["track"] = min(6, t["track"] + 2)
    g.build_colony(p)


@can("Old Mining Colony")
def can_old_mine(g, p, card):
    return bool(p.hand)


@play("Old Mining Colony")
def old_mine(g, p, card):
    g.discard_cards(p, 1)


@play("High Circles")
def circles(g, p, card):
    p.hand += g.draw_matching(1, test=lambda c: any("party" in r for r in c.get("requirements", [])))


# ------------------------------------------------------------ cartes inédites (data/inedites.json)
def on_pass(g, p):
    """Syndicat des huit heures : premier à passer dans la génération."""
    if p.has("Syndicat des huit heures") and not any(q.passed for q in g.players if q is not p):
        p.hand += g.draw(1)
        p.res["megacredits"] += 3
        g.note("Syndicat des huit heures : premier à passer, +1 carte et +3 M€", p, "info", "Syndicat des huit heures")


def on_goal(g, p):
    """Presse d'opposition : un adversaire prend un jalon ou finance une récompense."""
    for q in g.players:
        if q is not p and q.has("Presse d'opposition"):
            q.res["megacredits"] += 5
            g.note(f"Presse d'opposition : +5 M€ pour {q.name}", q, "info", "Presse d'opposition")


def on_production(g, p):
    """Caisson d'hibernation : un cube de moins, 8 M€ de plus. Les cubes ne sont pas des ressources de carte."""
    name = "Caisson d'hibernation"
    if p.resources.get(name):
        p.resources[name] -= 1
        p.res["megacredits"] += 8
        g.note(f"{name} : +8 M€ pour {p.name}, reste {p.resources[name]} cube(s)", p, "info", name)


@play("Caisson d'hibernation")
def caisson(g, p, card):
    p.resources[card["name"]] = 4


@play("Dernier convoi")
def convoy(g, p, card):
    p.tr -= 2


@play("Colloque interplanétaire")
def symposium(g, p, card):
    for q in rivals(g, p):
        if not q.bot:
            q.hand += g.draw(1)


def exchange(g, p, card):
    def then(sel):
        for o in sel:
            p.hand.remove(o["card"])
            g.discard.append(o["card"])
            p.res["megacredits"] += min(8, o["card"].get("cost", 0) // 2)
    g.ask(p, "Bourse d'Olympe : défaussez 1 carte et gagnez la moitié de son coût (8 M€ au plus)",
          [{"card": c} for c in p.hand], then, kind="cards")


ACTIONS["Bourse d'Olympe"] = (lambda g, p, c: bool(p.hand), exchange)
ACTIONS["Sanctuaire boréal"] = (lambda g, p, c: g.temperature <= -10, lambda g, p, c: g.add_resource(p, c["name"], 1))

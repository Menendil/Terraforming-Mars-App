"""Cartes dont les règles ne tiennent pas dans le JSON.

PLAY[nom](game, joueur, carte)      effet supplémentaire quand la carte est jouée
CAN_PLAY[nom](game, joueur, carte)  condition de jeu supplémentaire
ACTIONS[nom] = (possible?, faire)   action bleue particulière
TEXT dans texts.py décrit ces effets.
"""
PLAY, CAN_PLAY, ACTIONS = {}, {}, {}
# Prix en M€ des actions particulières : carte -> (prix, acier accepté). L'écran l'annonce avant de payer.
PRICES = {"Search For Life": (1, False), "United Nations Mars Initiative": (3, False), "Robinson Industries": (4, False),
          "St. Joseph of Cupertino Mission": (5, True)}


def play(*names):
    def deco(fn):
        for n in names:
            PLAY[n] = fn
        return fn
    return deco


def can(*names):
    def deco(fn):
        for n in names:
            CAN_PLAY[n] = fn
        return fn
    return deco


def adjacent(g, cell, tiles):
    return [n for n in g.neighbours(cell) if n["tile"] in tiles]


def options_resources(g, p, rtype, n):
    return [(f"+{n} sur {c['name']}", lambda c=c: g.add_resource(p, c["name"], n), c, p)
            for c in g.holders(p, rtype)]


def gain(p, res, n):
    def run():
        p.res[res] += n
    return run


# ----------------------------------------------------------- réactions
def on_card_played(g, owner, card):
    tags = card.get("tags", [])
    count = lambda *names: sum(tags.count(t) for t in names)
    cost = card.get("cost", 0)
    for q in g.players:
        if q.has("Saturn Systems"):
            q.prod["megacredits"] += count("jovian")
    extensions.on_card_played(g, owner, card)
    p = owner
    event = card["type"] == "event"
    if p.has("Decomposers"):
        g.add_resource(p, "Decomposers", count("animal", "plant", "microbe"))
    if p.has("Ecological Zone"):
        n = count("animal", "plant")
        if card["name"] == "Ecological Zone":  # ses propres badges comptent
            n = 2
        g.add_resource(p, "Ecological Zone", n)
    if p.has("Optimal Aerobraking") and event and "space" in tags:
        p.res["megacredits"] += 3
        p.res["heat"] += 3
    if p.has("Media Group") and event:
        p.res["megacredits"] += 3
    if p.has("Interplanetary Cinematics") and event:
        p.res["megacredits"] += 2
    if p.has("CrediCor") and card["type"] not in ("corporation", "prelude") and cost >= 20:
        p.res["megacredits"] += 4
    if p.has("Point Luna"):
        p.hand += g.draw(count("earth"))
    if p.has("Vitor"):
        vp = card.get("victoryPoints")
        if vp is not None and not (isinstance(vp, int) and vp <= 0):
            p.res["megacredits"] += 3
    if p.has("Viral Enhancers"):
        n = count("animal", "plant", "microbe")
        if card.get("resourceType") in ("Animal", "Microbe"):
            for _ in range(n):
                g.later(g.choose, p, "Viral Enhancers",
                        [(f"Ressource sur {card['name']}", lambda: g.add_resource(p, card["name"], 1), card, p),
                         ("Gagner 1 plante", gain(p, "plants", 1))])
        else:
            p.res["plants"] += n
    for _ in range(count("science")):
        if p.has("Mars University"):
            g.later(mars_university, g, p)
        if p.has("Olympus Conference"):
            g.later(olympus, g, p)


def on_standard(g, p, key):
    base = {"power": 11, "asteroid": 14, "aquifer": 18, "greenery": 23, "city": 25}
    if p.has("CrediCor") and base.get(key, 0) >= 20:
        p.res["megacredits"] += 4
    if p.has("Standard Technology"):
        p.res["megacredits"] += 3


def mars_university(g, p):
    def then(sel):
        for o in sel:
            p.hand.remove(o["card"])
            g.discard.append(o["card"])
            p.hand += g.draw(1)
    g.ask(p, "Mars University : défaussez une carte pour en piocher une ?",
          [{"card": c} for c in p.hand], then, 0, 1, kind="cards")


def olympus(g, p):
    name = "Olympus Conference"
    if not p.resources.get(name):
        g.add_resource(p, name, 1)
        return
    g.choose(p, name, [("Retirer 1 science et piocher", lambda: (g.add_resource(p, name, -1),
                                                                 p.hand.extend(g.draw(1)))),
                       ("Ajouter 1 science", lambda: g.add_resource(p, name, 1))])


# ----------------------------------------------------------- tuiles particulières
def mining_spaces(g, p, adjacent_only):
    out = [c for c in g.spaces_for(p, "land") if {"steel", "titanium"} & set(c["bonus"])]
    if adjacent_only:
        out = [c for c in out if any(n["owner"] == p.index and n["tile"] != "ocean"
                                     for n in g.neighbours(c))]
    return out


@can("Mining Rights", "Mining Area")
def can_mine(g, p, card):
    return bool(mining_spaces(g, p, card["name"] == "Mining Area"))


@play("Mining Rights", "Mining Area")
def mine(g, p, card):
    def after(cell):
        cell["card"] = card["name"]

        def take(res):
            p.prod[res] += 1
            p.resources[card["name"] + ":prod"] = res
        g.choose(p, "Quelle production augmenter ?",
                 [(f"+1 production d'{'acier' if r == 'steel' else 'titane'}", lambda r=r: take(r))
                  for r in ("steel", "titanium") if r in cell["bonus"]])
    g.place(p, "special", mining_spaces(g, p, card["name"] == "Mining Area"),
            f"Posez la tuile de {card['name']}", after)


def eco_spaces(g, p):
    return [c for c in g.spaces_for(p, "land") if adjacent(g, c, ("greenery",))]


def industrial_spaces(g, p):
    return [c for c in g.spaces_for(p, "land") if adjacent(g, c, ("city", "capital"))]


for _name, _spaces in (("Ecological Zone", eco_spaces), ("Industrial Center", industrial_spaces)):
    CAN_PLAY[_name] = lambda g, p, card, f=_spaces: bool(f(g, p))
    PLAY[_name] = lambda g, p, card, f=_spaces: g.place(
        p, "special", f(g, p), f"Posez la tuile de {card['name']}",
        lambda cell: cell.update(card=card["name"]))


def energy_city_spaces(g, p, name):
    if name == "Urbanized Area":
        return [c for c in g.spaces_for(p, "land") if len(adjacent(g, c, ("city", "capital"))) >= 2]
    if name == "Noctis City":
        noctis = [c for c in g.cells.values() if c.get("reserved") == "noctis"]
        if not noctis:  # cartes sans Noctis : une ville ordinaire
            return g.spaces_for(p, "city")
        return [c for c in noctis if c["tile"] is None]
    if name == "Lava Tube Settlement":
        return g.spaces_for(p, "volcanic")
    return g.spaces_for(p, "city")


@can("Urbanized Area", "Noctis City", "Lava Tube Settlement", "Immigrant City")
def can_city(g, p, card):
    if p.prod["energy"] < 1 or not energy_city_spaces(g, p, card["name"]):
        return False
    return card["name"] != "Immigrant City" or p.prod["megacredits"] >= -4 or p.has("Tharsis Republic")


@play("Urbanized Area", "Noctis City", "Lava Tube Settlement", "Immigrant City")
def special_city(g, p, card):
    name = card["name"]
    if name != "Lava Tube Settlement":  # sa production est déjà dans le JSON
        p.prod["energy"] -= 1

    def after(cell):
        cell["card"] = name
        if name == "Immigrant City":
            p.prod["megacredits"] = max(-5, p.prod["megacredits"] - 2)
    g.place(p, "city", energy_city_spaces(g, p, name), f"Posez la ville de {name}", after)


@can("Artificial Lake")
def can_lake(g, p, card):
    return not g.steps_left("oceans") or bool(g.spaces_for(p, "land"))


@can("Land Claim")
def can_claim(g, p, card):
    return bool(g.spaces_for(p, "land"))


@play("Land Claim")
def land_claim(g, p, card):
    def then(sel):
        g.cells[sel[0]["space"]]["claimed"] = p.index
    g.ask(p, "Réservez une case", [{"space": c["id"]} for c in g.spaces_for(p, "land")
                                   if c["claimed"] is None], then, kind="space")


# ----------------------------------------------------------- choix et dépenses
def plant_or_animal(plants, animals, microbes=0):
    def fn(g, p, card):
        opts = [(f"Gagner {plants} plantes", gain(p, "plants", plants))]
        if microbes:
            opts += options_resources(g, p, "Microbe", microbes)
        opts += options_resources(g, p, "Animal", animals)
        g.later(g.choose, p, card["name"], opts)
    return fn


PLAY["Large Convoy"] = plant_or_animal(5, 4)
PLAY["Imported Hydrogen"] = plant_or_animal(3, 2, 3)


@can("Local Heat Trapping")
def can_heat_trap(g, p, card):
    return p.res["heat"] >= 5


@play("Local Heat Trapping")
def heat_trap(g, p, card):
    p.res["heat"] -= 5
    plant_or_animal(4, 2)(g, p, card)


@can("Insulation")
def can_insulate(g, p, card):
    return p.prod["heat"] >= 1


@play("Insulation")
def insulate(g, p, card):
    def move(n):
        p.prod["heat"] -= n
        p.prod["megacredits"] += n
    g.choose(p, "Combien de production de chaleur convertir ?",
             [(str(n), lambda n=n: move(n)) for n in range(1, p.prod["heat"] + 1)])


@can("Moss", "Nitrophilic Moss")
def can_moss(g, p, card):
    need = 1 if card["name"] == "Moss" else 2
    return p.res["plants"] + p.has("Viral Enhancers") >= need


@play("Moss", "Nitrophilic Moss")
def moss(g, p, card):
    g.later(lambda: p.res.update(plants=max(0, p.res["plants"] - (1 if card["name"] == "Moss" else 2))))


@play("Nitrogen-Rich Asteroid")
def nitrogen(g, p, card):
    p.prod["plants"] += 4 if p.tags("plant", wild=True) >= 3 else 1


@play("Terraforming Ganymede")
def ganymede(g, p, card):
    g.raise_tr(p, 1 + p.tags("jovian"))


@play("Flooding")
def flooding(g, p, card):
    def after(cell):
        owners = {n["owner"] for n in g.neighbours(cell)
                  if n["tile"] and n["owner"] not in (None, -1, p.index)}
        if owners and not g.solo:
            opts = [(f"{g.players[i].name} : -4 M€", lambda i=i: steal(g, p, g.players[i], "megacredits", 4, False))
                    for i in owners]
            g.choose(p, "Retirer des M€ à un voisin ?", opts + [("Non", lambda: None)], auto=False)
    g.later(g.place_ocean, p, "ocean", after)


# ----------------------------------------------------------- attaques
@can("Asteroid Mining Consortium", "Great Escarpment Consortium")
def can_consortium(g, p, card):
    res = "titanium" if card["name"].startswith("Asteroid") else "steel"
    return bool(g.production_targets(p, res, 1))


@play("Asteroid Mining Consortium", "Great Escarpment Consortium")
def consortium(g, p, card):
    res = "titanium" if card["name"].startswith("Asteroid") else "steel"
    g.later(g.decrease_production, p, res, 1)
    g.later(lambda: p.prod.update({res: p.prod[res] + 1}))


@can("Energy Tapping", "Power Supply Consortium")
def can_tap(g, p, card):
    return True


@play("Energy Tapping", "Power Supply Consortium")
def tap(g, p, card):
    if not g.solo and not any(q.prod["energy"] > 0 for q in g.players):
        return  # on gagne puis on reperd la même production
    g.later(g.decrease_production, p, "energy", 1)
    g.later(lambda: p.prod.update(energy=p.prod["energy"] + 1))


@can("Hackers")
def can_hack(g, p, card):
    return p.prod["energy"] >= 1 and bool(g.production_targets(p, "megacredits", 2))


@play("Hackers")
def hack(g, p, card):
    g.later(g.decrease_production, p, "megacredits", 2)


def steal(g, p, q, res, n, keep):
    taken = min(n, q.res[res])
    q.res[res] -= taken
    g.attacked(p, q)
    g.plants_removed |= res == "plants" and taken > 0
    if keep:
        p.res[res] += taken


@play("Hired Raiders", "Sabotage")
def raid(g, p, card):
    raiding = card["name"] == "Hired Raiders"
    loot = (("steel", 2), ("megacredits", 3)) if raiding else \
        (("titanium", 3), ("steel", 4), ("megacredits", 7))
    names = {"steel": "acier", "titanium": "titane", "megacredits": "M€"}
    if g.solo:
        opts = [(f"{n} {names[r]}", gain(p, r, n if raiding else 0)) for r, n in loot]
    else:
        opts = [(f"{q.name} : {min(n, q.res[r])} {names[r]}",
                 lambda q=q, r=r, n=n: steal(g, p, q, r, n, raiding))
                for q in g.players if q is not p for r, n in loot if q.res[r] > 0]
    if opts:
        g.later(g.choose, p, card["name"], opts + [("Ne rien faire", lambda: None)], False)


@play("Virus")
def virus(g, p, card):
    opts = []
    for q in g.players:
        if q is p or q.has("Protected Habitats"):
            continue
        opts += [(f"{c['name']} ({q.name}) : -{min(2, q.card_resources(c))} animaux",
                  lambda q=q, c=c: (g.attacked(p, q), g.add_resource(q, c["name"], -2)), c, q)
                 for c in g.holders(q, "Animal", 1) if c["name"] != "Pets"]
        if q.res["plants"]:
            opts.append((f"{q.name} : -{min(5, q.res['plants'])} {'M€' if q.bot else 'plantes'}",
                         lambda q=q: steal(g, p, q, "plants", 5, False)))
    if opts:
        g.later(g.choose, p, "Virus", opts + [("Ne rien faire", lambda: None)], False)


# ----------------------------------------------------------- divers
def copyable(g, p, skip=()):
    """Cartes bâtiment dont Robotic Workforce peut copier la production."""
    out = []
    for c in p.played:
        if c["name"] in skip:
            continue
        tags = c.get("tags", [])
        if c["type"] == "event" or not ({"building", "wild"} & set(tags)):
            continue
        prod = dict(c.get("behavior", {}).get("production", {}))
        name = c["name"]
        if name in ("Urbanized Area", "Noctis City"):
            prod["energy"] = -1
        if name == "Immigrant City":
            prod = {"energy": -1, "megacredits": -2}
        if name in ("Mining Rights", "Mining Area"):
            res = p.resources.get(name + ":prod")
            prod = {res: 1} if res else {}
        sub = {"production": prod}
        if "decreaseAnyProduction" in c.get("behavior", {}):
            sub["decreaseAnyProduction"] = c["behavior"]["decreaseAnyProduction"]
        if prod and g.can_behavior(p, c, sub):
            out.append((c, sub))
    return out


@can("Robotic Workforce")
def can_robot(g, p, card):
    return bool(copyable(g, p))


@play("Robotic Workforce")
def robot(g, p, card):
    g.later(g.choose, p, "Copier la production de quelle carte ?",
            [(c["name"], lambda c=c, b=b: g.apply_behavior(p, c, b), c, p) for c, b in copyable(g, p)])


@play("Indentured Workers")
def indentured(g, p, card):
    p.next_discount = 8


@play("Special Design")
def design(g, p, card):
    p.next_bonus = 2


def play_from_hand(g, p, source, discount=0, bonus=0):
    """Jouer immédiatement une carte (Eccentric Sponsor, Ecology Experts)."""
    p.next_discount, p.next_bonus = discount, bonus
    cards = [c for c in p.hand if g.can_play(p, c)]

    def then(sel):
        g.play_card(p, next(i for i, c in enumerate(p.hand) if c is sel[0]["card"]))
    if not cards:
        p.next_discount = p.next_bonus = 0
        return
    g.ask(p, f"{source} : jouez une carte de votre main", [{"card": c} for c in cards], then, kind="cards")


@play("Eccentric Sponsor")
def sponsor(g, p, card):
    g.later(play_from_hand, g, p, card["name"], discount=25)


@play("Ecology Experts")
def experts(g, p, card):
    g.later(play_from_hand, g, p, card["name"], bonus=50)


# ----------------------------------------------------------- actions bleues
def fungus(g, p, card):
    g.choose(p, "Extreme-Cold Fungus",
             [("Gagner 1 plante", gain(p, "plants", 1))] + options_resources(g, p, "Microbe", 2))


ACTIONS["Extreme-Cold Fungus"] = (lambda g, p, c: True, fungus)


def search(g, p, card):
    g.pay(p, 1)
    for found in g.draw(1):
        life = "microbe" in found.get("tags", [])
        g.note(f"Search For Life révèle {found['name']}" + (" : de la vie !" if life else ""))
        if life:
            g.add_resource(p, card["name"], 1)
        g.discard.append(found)


ACTIONS["Search For Life"] = (lambda g, p, c: g.money(p) >= 1, search)


def infrastructure(g, p, card):
    def move(n):
        p.res["energy"] -= n
        p.res["megacredits"] += n
    g.choose(p, "Combien d'énergie convertir ?",
             [(str(n), lambda n=n: move(n)) for n in range(1, p.res["energy"] + 1)])


ACTIONS["Power Infrastructure"] = (lambda g, p, c: p.res["energy"] > 0, infrastructure)


def unmi(g, p, card):
    g.pay(p, 3)
    g.raise_tr(p, 1)


ACTIONS["United Nations Mars Initiative"] = (lambda g, p, c: p.tr_raised and g.money(p) >= 3 and g.can_afford_tr(p, 1, 3), unmi)


def robinson(g, p, card):
    names = {"megacredits": "M€", "steel": "acier", "titanium": "titane", "plants": "plantes",
             "energy": "énergie", "heat": "chaleur"}
    low = min(p.prod.values())

    def up(res):
        g.pay(p, 4)
        p.prod[res] += 1
    g.choose(p, "Quelle production augmenter (4 M€) ?",
             [(names[r], lambda r=r: up(r)) for r in p.prod if p.prod[r] == low])


ACTIONS["Robinson Industries"] = (lambda g, p, c: g.money(p) >= 4, robinson)


@play("Tharsis Republic")
def tharsis(g, p, card):
    if g.solo:  # les deux villes neutres comptent
        p.prod["megacredits"] += 2


import extensions  # noqa: E402  (les cartes des extensions s'ajoutent aux tables ci-dessus)

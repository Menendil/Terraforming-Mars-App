"""Ce que rapporte ou coûte maintenant une carte dont l'effet varie avec la partie.

Les montants viennent du moteur lui-même : l'écran annonce ce que la carte donnera. Les réactions des autres cartes
et les bonus de case n'y sont pas.
"""
from engine import COLONIES, RES
from special import PLAY
from turmoil import permit_targets

# Effets immédiats et sans choix : on les applique, on regarde la différence, on remet tout en place.
DIRECT = ("Nitrogen-Rich Asteroid", "Community Services", "Quantum Communications", "Cloud Tourism", "Interplanetary Trade",
          "Hermetic Order of Mars", "Red Tourism Wave")


def varies(x):
    """Un montant qui dépend de la partie, et non un nombre fixe."""
    return isinstance(x, dict) and bool({"tag", "cities", "colonies", "floaters", "eventsPlayed"} & set(x))


def amounts(g, p, b):
    """Montants variables d'un effet décrit par des données : [sorte, ressource, nombre]."""
    out = [[kind, r, g.count(p, v)] for kind in ("production", "stock") for r, v in b.get(kind, {}).items() if varies(v)]
    if varies(b.get("addResources")):
        out.append(["held", "here", g.count(p, b["addResources"])])
    add = b.get("addResourcesToAnyCard") or []
    for spec in add if isinstance(add, list) else [add]:
        if varies(spec.get("count")):
            room = g.holders(p, spec.get("type"), spec.get("min", 0), any_type=not spec.get("type"), tag=spec.get("tag"))
            out.append(["held", spec.get("type"), g.count(p, spec["count"]) if room else 0])
    draw = b.get("drawCard")
    if isinstance(draw, dict) and varies(draw.get("count")):
        out.append(["cards", None, g.count(p, draw["count"])])
    send = b.get("turmoil", {}).get("sendDelegates", {}).get("count")
    if varies(send):
        out.append(["delegates", None, min(g.count(p, send), g.turmoil.reserve[p.index]) if g.turmoil else 0])
    return out


def direct(g, p, card):
    """Différence de stock et de production après un effet immédiat."""
    res, prod, boosted, p.boosted = dict(p.res), dict(p.prod), p.boosted, True  # sans déclencher Suitable Infrastructure
    try:
        PLAY[card["name"]](g, p, card)
        return [[kind, r, now[r] - old[r]] for kind, now, old in (("production", p.prod, prod), ("stock", p.res, res))
                for r in RES if now[r] != old[r]]
    finally:
        p.res.update(res)
        dict.update(p.prod, prod)
        p.boosted = boosted


def terraforming(g, p, card, b):
    """NT gagnés, quand ce n'est pas le nombre imprimé : paramètre au maximum, seuil franchi, badges."""
    if "or" in b:
        return []
    printed = b.get("tr", 0) + sum(b.get("global", {}).values()) + ("greenery" in b) + (b["ocean"].get("count", 1) if "ocean" in b else 0)
    if card["name"] == "Flooding":
        printed += 1
    if card["name"] == "Atmoscoop":  # au choix : le compte exact dépend du paramètre retenu
        return []
    real = g.tr_steps(p, card, b)
    return [["tr", None, real]] if real != printed or card["name"] == "Terraforming Ganymede" else []


def targets(g, p, card, b):
    """Ce que chaque adversaire peut perdre : [sorte, ressource, nombre négatif, joueur]."""
    if g.solo:
        return []
    others, name = [q for q in g.players if q is not p], card["name"]
    limits = {"Virus": (("plants", 5),), "Hired Raiders": (("steel", 2), ("megacredits", 3)), "Air Raid": (("megacredits", 5),),
              "Sabotage": (("titanium", 3), ("steel", 4), ("megacredits", 7)), "Comet for Venus": (("megacredits", 4),),
              "Law Suit": (("megacredits", 3),), "Special Permit": (("plants", 4),)}.get(name, ())
    if b.get("removeAnyPlants"):
        limits = (("plants", b["removeAnyPlants"]),)
    allowed = {"Comet for Venus": [q for q in others if q.tags("venus")], "Law Suit": [g.players[i] for i in sorted(p.attackers)],
               "Special Permit": permit_targets(g, p),
               "Virus": [q for q in others if not q.has("Protected Habitats")]}.get(name, others)
    if b.get("removeAnyPlants"):
        allowed = [q for q in g.plant_targets(p) if q is not p]
    out = []
    for q in allowed:
        found = {}
        for r, n in limits:  # MarsBot n'a que des M€ : une seule ligne, la plus forte
            r2 = "megacredits" if q.bot else r
            found[r2] = max(found.get(r2, 0), min(n, q.res[r]))
        out += [["stock", r, -n, q.index] for r, n in found.items() if n]
        if name == "Virus":
            animals = max((min(2, q.card_resources(c)) for c in g.holders(q, "Animal", 1) if c["name"] != "Pets"), default=0)
            out += [["held", "Animal", -animals, q.index]] if animals else []
    if limits and not out:
        out.append(["none", None, 0])
    return out


def special(g, p, card):
    name = card["name"]
    if name in DIRECT:
        return direct(g, p, card) or [["stock", "megacredits", 0]]
    if name == "Io Sulphur Research":
        return [["cards", None, 3 if p.tags("venus", wild=True) >= 3 else 1]]
    if name == "Insulation":
        return [["production", "heat", -p.prod["heat"], None, True], ["production", "megacredits", p.prod["heat"], None, True]]
    if name == "Public Plans":
        return [["stock", "megacredits", sum(c is not card for c in p.hand), None, True]]
    if name == "Productive Outpost":
        total = {}
        for t in g.colony_tiles:
            kind, n = COLONIES[t["name"]]["owner"]
            key = ("stock", kind) if kind in RES else ("held", COLONIES[t["name"]]["resource"]) if kind == "resource" else ("cards", None)
            total[key] = total.get(key, 0) + n * t["owners"].count(p.index)
        return [[*k, n] for k, n in total.items() if n] or [["none", None, 0]]
    return []


def points(g, p, card, b):
    """Points de victoire qui dépendent de la partie, au moment présent."""
    v = card.get("victoryPoints")
    if not isinstance(v, dict) or "nextToThis" in v or "resourcesHere" in v:
        return []
    per = v.get("per", 1)
    if "cities" in v:  # la ville que pose la carte compte
        return [["vp", None, (g.cities() + ("city" in b)) // per]]
    if "colonies" in v:
        return [["vp", None, (g.colony_count() + ("buildColony" in b.get("colonies", {}))) // per]]
    return [["vp", None, g.card_points(p, card)]]


def forecast(g, p, card):
    """[{kind, res, n, who, most, action}] : who = l'adversaire touché, most = au plus, action = gain de l'action bleue."""
    b, a = card.get("behavior") or {}, card.get("action") or {}
    rows = terraforming(g, p, card, b)
    p.played.append(card)  # ses propres badges comptent
    try:
        rows += amounts(g, p, b) + special(g, p, card) + targets(g, p, card, b) + points(g, p, card, b)
        acts = [r for x in (a["or"]["behaviors"] if "or" in a else [a]) for r in amounts(g, p, x)]
    finally:
        p.played.pop()
    keys = ("kind", "res", "n", "who", "most")
    return [dict(zip(keys, (*r, None, None)[:5]), action=flag) for rows, flag in ((rows, False), (acts, True)) for r in rows]

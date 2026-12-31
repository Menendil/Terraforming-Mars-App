"""Ce que l'interface reçoit, et le rejeu d'une sauvegarde."""
from contextlib import contextmanager

import re
import ai
import texts
from automa import LEVELS
from forecast import forecast
from engine import COLONIES, FR, LIMITS, MECHANICS, STANDARDS, Game, load, special_actions

PALETTE = 20  # nombre de couleurs proposées (voir PALETTE dans app.js)


def check_colors(colors, count):
    """Une couleur différente par joueur ; à défaut, les premières de la palette."""
    if colors is None:
        return list(range(count))
    if (not isinstance(colors, list) or len(colors) != count or len(set(colors)) != count
            or any(type(c) is not int or not 0 <= c < PALETTE for c in colors)):
        raise ValueError("Chaque joueur doit avoir sa propre couleur")
    return colors


def player_colors(meta):
    """Couleurs des joueurs, et de MarsBot s'il joue : un gris, ou un ton qui tranche avec celui du joueur."""
    colors = check_colors(meta.get("colors"), len(meta["names"]))
    return colors + [0 if colors[0] in (7, 13) else 13] if meta.get("automa") else colors


def automa_level(body, names):
    """Niveau de MarsBot demandé, ou None. Il ne joue que contre un joueur seul."""
    level = body.get("automa")
    if level and (level not in LEVELS or len(names) != 1):
        raise ValueError("MarsBot joue contre un seul joueur")
    return level or None


def add_ais(body, seats):
    """Ajoute les joueurs IA demandés à la liste [(nom, couleur)] ; renvoie leur niveau, dans le même ordre."""
    wanted = body.get("ai") or {}
    n, level = wanted.get("count", 0), wanted.get("level")
    if not n:
        return []
    if type(n) is not int or level not in ai.LEVELS or not 1 <= n <= 5 - len(seats):
        raise ValueError("Nombre ou niveau d'IA impossible")
    used, colors = {s[0].lower() for s in seats}, {s[1] for s in seats}
    for name in [x for x in ("Ada", "Vega", "Orion", "Lyra", "Atlas", "Nova", "Titus", "Selene", "Hugo")
                 if x.lower() not in used][:n]:
        color = next(k for k in range(PALETTE) if k not in colors)
        colors.add(color)
        seats.append((name, color))
    return [level] * n


def ai_table(meta):
    """Les joueurs IA d'une partie, ou None. meta["ais"] : le niveau de chaque place, None pour un humain."""
    brains = {i: ai.Brain(level) for i, level in enumerate(meta.get("ais") or []) if level}
    return ai.Table(brains, lambda history: replay({"meta": meta, "history": history})) if brains else None


def ai_turn(game, table):
    """La place de l'IA qui doit jouer maintenant, ou None."""
    if not table or game.over:
        return None
    return next((i for i in table.brains if game.pending_for(i)
                 or (not game.queue and game.stage == "actions" and game.active == i)), None)


def score_setting(value):
    """Scores visibles pendant la partie : "all", "mine" (le sien) ou "none". Avant la 1.14 : vrai ou faux."""
    value = {True: "all", False: "mine"}.get(value, value)
    if value not in ("all", "mine", "none"):
        raise ValueError("Réglage des scores inconnu")
    return value


def new_game(meta):
    game = Game(meta["names"], seed=meta["seed"], prelude=meta["prelude"], draft=meta["draft"],
                parallel=meta.get("parallel", False), banned=meta.get("banned", ()),
                map=meta.get("map", "Tharsis"), goals=meta.get("goals", "map"), ext=meta.get("ext"),
                rules=meta.get("rules", 1), automa=meta.get("automa"), test=meta.get("test") or ())
    game.show_scores = score_setting(meta.get("scores", True))
    return game


def replay(data):
    """Une sauvegarde = la graine du hasard + tous les choix, rejoués dans l'ordre."""
    game = new_game(data["meta"])
    for kind, value in data["history"]:
        if kind == "answer":
            # [choix, place] à plusieurs appareils, [choix] sur un seul : une partie peut passer de l'un à l'autre
            game.answer(*value) if value and isinstance(value[0], list) else game.answer(value)
        else:
            game.act(value)
    return game


def answer(game, picks, then=None, seat=None):
    """Répond à la décision en cours ; then : préludes choisis en même temps que la corporation.
    Renvoie les choix à ajouter à l'historique, sous la même forme que deux réponses séparées."""
    d = game.pending() if seat is None else game.pending_for(seat)
    moves = [picks]
    if then is not None:
        following = game.followup(d)
        game.check(d, picks)
        game.check(following, then)
        moves.append(then)
    for m in moves:
        game.answer(m, seat)
    return [["answer", m if seat is None else [m, seat]] for m in moves]


def ways(g, p, card):
    """Pour une action bleue payable autrement qu'en M€ : ses options et leurs moyens de paiement. Vide sinon."""
    out, money = [], p.res["megacredits"]
    for choice, label, cost, steel, titanium in g.ways(p, card):
        short, auto, rates = max(0, cost - money), {}, {}
        for r, ok in (("steel", steel), ("titanium", titanium), ("heat", p.has("Helion") and cost)):
            if ok and p.res[r]:
                value = g.values(p).get(r, 1)
                rates[r] = [FR[r].capitalize(), value, p.res[r]]
                auto[r] = min(p.res[r], -(-short // value))  # les M€ d'abord, le reste seulement s'il en manque
                short = max(0, short - auto[r] * value)
        if set(rates) == {"heat"} and not auto["heat"]:
            rates = {}
        out.append({"choice": choice, "label": label, "cost": cost, "auto": auto, "rates": rates, "usable": list(rates)})
    return out if any(w["usable"] for w in out) else []


def heat_price(g, d):
    """Helion paie en chaleur ce qui manque en M€ : prix annoncé dans la question, pour demander confirmation."""
    p, price = d.player, re.search(r"(\d+) M€", d.title)
    if g.stage == "setup" or not p.has("Helion") or not price or not re.search(r"achete|payer|jouer ce prélude", d.title, re.I):
        return None
    return {"each": "chacune" in d.title, "cost": int(price[1])}


def card_view(g, card, p=None, once=True):
    out = {"name": card["name"], "type": card["type"], "tags": card.get("tags", []),
           "cost": card.get("cost"), "text": texts.card_text(card),
           "req": texts.requirement_text(card), "vp": texts.points_text(card),
           "money": card.get("startingMegaCredits") if card["type"] == "corporation" else None}
    for k in ("behavior", "action", "firstAction", "cardDiscount", "requirements", "startingMegaCredits"):
        out[k] = card.get(k)
    if p:
        if card.get("cost") is not None:
            out["price"] = g.cost(p, card, once)
        if card.get("resourceType"):
            out["resources"] = p.card_resources(card)
            out["resourceType"] = card["resourceType"]
        elif card["name"] == "Caisson d'hibernation":
            out["resources"], out["resourceType"] = p.card_resources(card), "cube(s)"
        out["hasAction"] = "action" in card or card["name"] in special_actions()
        out["used"] = card["name"] in p.used
        out["points"] = g.card_points(p, card)
        out["victoryPoints"] = card.get("victoryPoints")
    return out


def ranking(g, award):
    """Classement actuel pour une récompense : [place, joueur, valeur], à égalité la même place."""
    values = [g.measure(p, award["counter"]) for p in g.players]
    return sorted([1 + sum(w > v for w in values), i, v] for i, v in enumerate(values))


@contextmanager
def as_started(g, p):
    """Au départ, fait comme si la corporation et les préludes choisis étaient en jeu : badges, stock et productions fixes."""
    if g.stage != "setup" or not p.preview:
        yield
        return
    played, res, prod = p.played, dict(p.res), dict(p.prod)
    p.played = p.preview
    try:
        for c in p.preview:
            p.res["megacredits"] += c.get("startingMegaCredits", 0)
            for kind, target in (("stock", p.res), ("production", p.prod)):
                for r, n in c.get("behavior", {}).get(kind, {}).items():
                    if isinstance(n, int):
                        dict.__setitem__(target, r, target[r] + n)
        yield
    finally:
        p.played = played
        p.res.update(res)
        dict.update(p.prod, prod)


def availability(g, p, card):
    """Ce qui empêche de jouer une carte. why : [sorte, texte], avec pour sorte
    never (paramètre global dépassé), wait (paramètre global pas encore atteint) ou player (condition du joueur).
    need : M€ à avoir, une fois déduits métaux et autres moyens de paiement ; None tant que le budget est inconnu."""
    with as_started(g, p):
        why = []
        for r in card.get("requirements", []):
            one = dict(card, requirements=[r])
            if g.requirement_ok(p, one):
                continue
            name = next((k for k in LIMITS if k in r), None)
            text = texts.requirement_text(one)
            if name:
                now = getattr(g, name)
                text += f" (actuel : {now}{ {'temperature': ' °C', 'oceans': ''}.get(name, ' %')})"
            why.append(["never" if r.get("max") else "wait" if name else "player", text])
        if not why and not g.requirement_ok(p, card):
            why.append(["player", "badges manquants : " + texts.requirement_text(card)])
        if not why and not g.can_play(p, card, free_cost=True):
            why.append(["player", "effet impossible pour l'instant"])
        known = g.stage != "setup" or bool(p.preview)
        tags, values = card.get("tags", []), g.values(p)
        other = sum(p.res[r] * values[r] for r, t in (("steel", "building"), ("titanium", "space")) if t in tags)
        other += sum(v * n for v, n in g.substitutes(p, card).values()) + g.money(p) - p.res["megacredits"]
        need = max(0, g.cost(p, card) - other) if known else None
        return {"why": why, "need": need, "have": p.res["megacredits"]}


def offered(g, card, p, once=True):
    """Une carte à projet qu'on peut prendre ou garder : avec ce qui manque pour la jouer."""
    out = card_view(g, card, p, once)
    if card.get("cost") is not None:
        out["avail"] = availability(g, p, card)
        with as_started(g, p):
            out["now"] = forecast(g, p, card)
    return out


def turn_order(g, turn):
    """Les joueurs qui joueront après celui-ci, dans l'ordre ; ceux qui ont passé n'y sont plus."""
    n = len(g.players)
    order = [(turn + i) % n for i in range(1, n)]
    return [i for i in order if not g.players[i].passed] if g.stage == "actions" else order


def state(g, seat=None):
    """Ce que voit un joueur. seat=None : écran partagé (celui qui doit jouer)."""
    d = g.pending() if seat is None else g.pending_for(seat)
    turn = g.pending().player if g.pending() else g.players[g.active]
    viewer = turn if seat is None else g.players[seat]
    decision = None
    if d:
        options = []
        for o in d.options:
            if "card" in o:
                options.append({"card": offered(g, o["card"], d.player, once=o["card"] in d.player.hand)})
            elif "space" in o:
                options.append({"space": o["space"]})
            else:
                about, *owner = o.get("about") or (None,)  # la carte dont il s'agit, chez son propriétaire
                options.append({"label": o["label"], "about": about and card_view(g, about, *owner)})
        following = g.followup(d)
        # Un choix qui vient d'une carte : son titre commence par le nom de la carte.
        source = next((c for c in d.player.played if d.kind == "choice" and d.title.split(" : ")[0] == c["name"]), None)
        decision = {"player": d.player.index, "title": d.title, "kind": d.kind,
                    "source": source and card_view(g, source, d.player),
                    "min": d.min, "max": d.max, "options": options, "price": heat_price(g, d),
                    "then": None if following is None else {
                        "min": following.min, "max": following.max,
                        "options": [{"card": card_view(g, o["card"], d.player)} for o in following.options]},
                    "refs": [offered(g, c, d.player, once=False) for c in d.extra.get("refs", [])],
                    "chosen": [card_view(g, c) for c in d.player.preview] if g.stage == "setup" else []}
    actions = g.turn_actions() if viewer.index == g.active else []
    for a in actions:
        if a["type"] == "play":
            card = viewer.hand[a["index"]]
            tags = card.get("tags", [])
            usable = {"steel": "building" in tags, "titanium": "space" in tags,
                      "heat": viewer.has("Helion")}
            reserve = 5 if card["name"] == "Local Heat Trapping" else 0
            a["auto"] = g.card_payment(viewer, card)
            a["rates"] = {k: [FR[k].capitalize(), g.values(viewer).get(k, 1), viewer.res[k] - (reserve if k == "heat" else 0)]
                          for k, v in usable.items() if v}
            for k, (value, n) in g.substitutes(viewer, card).items():
                a["rates"][k] = [FR[k].capitalize() if k in FR else f"Ressources de {k}", value, n]
            a["usable"] = [k for k, r in a["rates"].items() if r[2] > 0]
        elif a["type"] == "card":
            a["ways"] = ways(g, viewer, next(c for c in viewer.played if c["name"] == a["name"]))
        elif viewer.has("Helion"):
            a["heat"] = max(0, (g.due(viewer, a) or 0) - viewer.res["megacredits"])
    players, shown = [], getattr(g, "show_scores", "all")
    for p in g.players:
        players.append({
            "name": p.name, "tr": p.tr, "res": p.res, "prod": p.prod, "passed": p.passed,
            "values": g.values(p), "handCount": len(p.hand),
            "bot": dict(p.view(), cards=[card_view(g, c) for c in p.cards]) if p.bot else None,
            "corpCard": card_view(g, p.corp, p) if p.corp else None, "corp": p.corp["name"] if p.corp else None,
            "played": [card_view(g, c, p) for c in p.played],
            "tags": {} if p.bot else {t: p.tags(t) for t in texts.TAGS if p.tags(t)},
            "score": g.score(p) if g.over or shown == "all" or shown == "mine" and p is viewer else None,
            "plantCost": g.plant_cost(p),
            "fleets": p.fleets - p.trades, "floaters": g.floaters(p)})
    return {
        "solo": g.solo, "generation": g.generation, "lastGeneration": g.last_generation,
        "temperature": g.temperature, "oxygen": g.oxygen, "oceans": g.oceans,
        "venus": g.venus if g.with_venus else None, "rows": g.board["rows"],
        "limits": {k: v[:2] for k, v in g.limits.items()}, "tracks": {k: sorted(v.items()) for k, v in g.tracks.items()},
        "colonyTiles": [dict(t, trade=COLONIES[t["name"]]["trade"], owner=COLONIES[t["name"]]["owner"],
                             buildText=COLONIES[t["name"]]["buildText"], resource=COLONIES[t["name"]].get("resource"))
                        for t in g.colony_tiles],
        "turmoil": g.turmoil.view() if g.turmoil else None,
        "order": turn_order(g, turn.index), "first": g.first, "deck": len(g.deck), "discard": len(g.discard),
        "tradeCosts": g.trade_costs(viewer) if g.with_colonies else {},
        "active": g.active, "viewer": viewer.index, "turn": turn.index, "over": g.over, "stage": g.stage,
        "won": g.over and (g.score(g.players[0])["total"] > g.score(g.automa)["total"] and not g.lost if g.automa
                           else g.solo and g.terraformed()), "lost": g.lost,
        "players": players, "hand": [offered(g, c, viewer) for c in viewer.hand],
        "cells": [{k: c.get(k) for k in ("id", "row", "x", "kind", "bonus", "tile", "owner",
                                         "claimed", "reserved", "card", "nomads", "cathedral")} for c in g.cells.values()],
        "colonies": g.colonies,
        "milestones": [dict(m, owner=g.claimed.get(i)) for i, m in enumerate(g.milestones)],
        "awards": [dict(a, owner=g.funded.get(i), ranks=ranking(g, a)) for i, a in enumerate(g.awards)],
        "awardCost": g.award_cost(viewer), "milestoneCost": g.milestone_cost(viewer),
        "standards": {k: {"name": n, "cost": g.standard_cost(viewer, k)} for k, (n, _) in STANDARDS.items()
                      if g.has_standard(k)},
        "decision": decision, "actions": actions, "stats": g.stats if g.over else None, "log": g.log[-120:], "map": g.board["name"]}


def catalog():
    """Ce qu'on peut choisir avant la partie : cartes à bannir, jalons et récompenses."""
    goals, maps = load("objectifs"), [m["name"] for m in load("maps")]
    sizes = {}
    for c in load("extensions") + load("inedites"):
        needs = c.get("needs", [])
        size = sizes.setdefault(c["set"], {"cards": 0, "rules": 0, "venusCards": 0, "venusRules": 0, "needs": {}})
        kind = "rules" if c["set"] in MECHANICS and needs else "cards"
        size[kind] += 1
        if c.get("needsVenus") or c.get("needsFloaters"):  # flotteurs : seulement avec la mécanique de Vénus
            size["venus" + kind.capitalize()] += 1
        if c["set"] not in MECHANICS:
            key = "+".join(needs)
            size["needs"][key] = size["needs"].get(key, 0) + 1
    starters = sizes["prelude2"]["starters"] = {}  # corporations et préludes, selon l'extension qu'ils demandent
    for c in load("prelude2"):
        key = "corporations" if c["type"] == "corporation" else "+".join(["preludes", *c.get("needs", [])])
        starters[key] = starters.get(key, 0) + 1
    return {"goals": goals, "maps": maps, "extensions": sizes, "cards": [{"name": c["name"], "kind": kind, "type": c["type"], "tags": c.get("tags", []), "cost": c.get("cost"),
             "text": texts.card_text(c), "set": c.get("set")}
            for kind, file in (("corporations", "corporations"), ("preludes", "preludes"), ("cartes", "cartes"),
                               ("cartes", "extensions"), ("corporations", "prelude2"), ("preludes", "prelude2"),
                               ("corporations", "inedites"), ("preludes", "inedites"), ("cartes", "inedites"))
            for c in sorted(load(file), key=lambda c: c["name"])
            if file not in ("prelude2", "inedites") or {"corporation": "corporations", "prelude": "preludes"}.get(c["type"], "cartes") == kind]}

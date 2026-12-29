"""Ce que l'interface reçoit, et le rejeu d'une sauvegarde."""
import ai
import texts
from automa import LEVELS
from engine import COLONIES, FR, MECHANICS, STANDARDS, Game, load, special_actions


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


def new_game(meta):
    game = Game(meta["names"], seed=meta["seed"], prelude=meta["prelude"], draft=meta["draft"],
                parallel=meta.get("parallel", False), banned=meta.get("banned", ()),
                map=meta.get("map", "Tharsis"), goals=meta.get("goals", "map"), ext=meta.get("ext"),
                rules=meta.get("rules", 1), automa=meta.get("automa"))
    game.show_scores = meta.get("scores", True)  # sinon, chacun ne voit que le sien jusqu'à la fin
    return game


def replay(data):
    """Une sauvegarde = la graine du hasard + tous les choix, rejoués dans l'ordre."""
    game = new_game(data["meta"])
    for kind, value in data["history"]:
        if kind == "answer":
            game.answer(*value) if game.parallel else game.answer(value)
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
        out["hasAction"] = "action" in card or card["name"] in special_actions()
        out["used"] = card["name"] in p.used
        out["points"] = g.card_points(p, card)
        out["victoryPoints"] = card.get("victoryPoints")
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
                options.append({"card": card_view(g, o["card"], d.player, once=o["card"] in d.player.hand)})
            elif "space" in o:
                options.append({"space": o["space"]})
            else:
                options.append({"label": o["label"]})
        following = g.followup(d)
        decision = {"player": d.player.index, "title": d.title, "kind": d.kind,
                    "min": d.min, "max": d.max, "options": options,
                    "then": None if following is None else {
                        "min": following.min, "max": following.max,
                        "options": [{"card": card_view(g, o["card"], d.player)} for o in following.options]},
                    "refs": [card_view(g, c, d.player, once=False) for c in d.extra.get("refs", [])]}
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
    players = []
    for p in g.players:
        players.append({
            "name": p.name, "tr": p.tr, "res": p.res, "prod": p.prod, "passed": p.passed,
            "values": g.values(p), "handCount": len(p.hand),
            "bot": dict(p.view(), cards=[card_view(g, c) for c in p.cards]) if p.bot else None,
            "corpCard": card_view(g, p.corp, p) if p.corp else None, "corp": p.corp["name"] if p.corp else None,
            "played": [card_view(g, c, p) for c in p.played],
            "tags": {} if p.bot else {t: p.tags(t) for t in texts.TAGS if p.tags(t)},
            "score": g.score(p) if p is viewer or g.over or getattr(g, "show_scores", True) else None,
            "plantCost": g.plant_cost(p),
            "fleets": p.fleets - p.trades, "floaters": g.floaters(p)})
    return {
        "solo": g.solo, "generation": g.generation, "lastGeneration": g.last_generation,
        "temperature": g.temperature, "oxygen": g.oxygen, "oceans": g.oceans,
        "venus": g.venus if g.with_venus else None,
        "colonyTiles": [dict(t, trade=COLONIES[t["name"]]["trade"], owner=COLONIES[t["name"]]["owner"],
                             buildText=COLONIES[t["name"]]["buildText"], resource=COLONIES[t["name"]].get("resource"))
                        for t in g.colony_tiles],
        "turmoil": g.turmoil.view() if g.turmoil else None,
        "order": turn_order(g, turn.index), "first": g.first, "deck": len(g.deck), "discard": len(g.discard),
        "tradeCosts": g.trade_costs(viewer) if g.with_colonies else {},
        "active": g.active, "viewer": viewer.index, "turn": turn.index, "over": g.over, "stage": g.stage,
        "won": g.over and (g.score(g.players[0])["total"] > g.score(g.automa)["total"] and not g.lost if g.automa
                           else g.solo and g.terraformed()), "lost": g.lost,
        "players": players, "hand": [card_view(g, c, viewer) for c in viewer.hand],
        "cells": [{k: c.get(k) for k in ("id", "row", "x", "kind", "bonus", "tile", "owner",
                                         "claimed", "reserved", "card", "nomads", "cathedral")} for c in g.cells.values()],
        "colonies": g.colonies,
        "milestones": [dict(m, owner=g.claimed.get(i)) for i, m in enumerate(g.milestones)],
        "awards": [dict(a, owner=g.funded.get(i)) for i, a in enumerate(g.awards)],
        "awardCost": g.award_cost(viewer), "milestoneCost": g.milestone_cost(viewer),
        "standards": {k: {"name": n, "cost": g.standard_cost(viewer, k)} for k, (n, _) in STANDARDS.items()
                      if g.has_standard(k)},
        "decision": decision, "actions": actions, "stats": g.stats if g.over else None, "log": g.log[-120:], "map": g.board["name"]}


def catalog():
    """Ce qu'on peut choisir avant la partie : cartes à bannir, jalons et récompenses."""
    goals = load("objectifs")
    sizes = {}
    for c in load("extensions"):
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
    return {"goals": goals, "extensions": sizes, "cards": [{"name": c["name"], "kind": kind, "type": c["type"], "tags": c.get("tags", []), "cost": c.get("cost"),
             "text": texts.card_text(c), "set": c.get("set")}
            for kind, file in (("corporations", "corporations"), ("preludes", "preludes"), ("cartes", "cartes"),
                               ("cartes", "extensions"), ("corporations", "prelude2"), ("preludes", "prelude2"))
            for c in sorted(load(file), key=lambda c: c["name"])
            if file != "prelude2" or c["type"] + "s" == kind]}

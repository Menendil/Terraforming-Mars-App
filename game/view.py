"""Ce que l'interface reçoit, et le rejeu d'une sauvegarde."""
import texts
from engine import AWARD_COSTS, STANDARDS, Game, load


def new_game(meta):
    return Game(meta["names"], seed=meta["seed"], prelude=meta["prelude"], draft=meta["draft"],
                parallel=meta.get("parallel", False), banned=meta.get("banned", ()),
                map=meta.get("map", "Tharsis"), goals=meta.get("goals", "map"))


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


def card_view(g, card, p=None):
    out = {"name": card["name"], "type": card["type"], "tags": card.get("tags", []),
           "cost": card.get("cost"), "text": texts.card_text(card),
           "req": texts.requirement_text(card), "vp": texts.points_text(card),
           "money": card.get("startingMegaCredits") if card["type"] == "corporation" else None}
    for k in ("behavior", "action", "firstAction", "cardDiscount", "requirements", "startingMegaCredits"):
        out[k] = card.get(k)
    if p:
        if card.get("cost") is not None:
            out["price"] = g.cost(p, card)
        if card.get("resourceType"):
            out["resources"] = p.card_resources(card)
            out["resourceType"] = card["resourceType"]
        out["hasAction"] = "action" in card or card["name"] in ("Extreme-Cold Fungus", "Search For Life",
                                                              "Power Infrastructure",
                                                              "United Nations Mars Initiative",
                                                              "Robinson Industries")
        out["used"] = card["name"] in p.used
        out["points"] = g.card_points(p, card)
        out["victoryPoints"] = card.get("victoryPoints")
    return out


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
                options.append({"card": card_view(g, o["card"], d.player)})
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
                    "refs": [card_view(g, c, d.player) for c in d.extra.get("refs", [])]}
    actions = g.turn_actions() if viewer.index == g.active else []
    for a in actions:
        if a["type"] == "play":
            card = viewer.hand[a["index"]]
            tags = card.get("tags", [])
            usable = {"steel": "building" in tags, "titanium": "space" in tags,
                      "heat": viewer.has("Helion")}
            reserve = 5 if card["name"] == "Local Heat Trapping" else 0
            a["auto"] = g.payment(viewer, g.cost(viewer, card), usable["steel"], usable["titanium"], reserve)
            a["usable"] = [k for k, v in usable.items() if v and viewer.res[k] > 0]
    players = []
    for p in g.players:
        players.append({
            "name": p.name, "tr": p.tr, "res": p.res, "prod": p.prod, "passed": p.passed,
            "values": g.values(p), "handCount": len(p.hand),
            "corpCard": card_view(g, p.corp, p) if p.corp else None, "corp": p.corp["name"] if p.corp else None,
            "played": [card_view(g, c, p) for c in p.played],
            "tags": {t: p.tags(t) for t in texts.TAGS if p.tags(t)},
            "score": g.score(p), "plantCost": g.plant_cost(p)})
    return {
        "solo": g.solo, "generation": g.generation, "lastGeneration": g.last_generation,
        "temperature": g.temperature, "oxygen": g.oxygen, "oceans": g.oceans,
        "active": g.active, "viewer": viewer.index, "turn": turn.index, "over": g.over, "stage": g.stage,
        "won": g.over and g.solo and g.terraformed(),
        "players": players, "hand": [card_view(g, c, viewer) for c in viewer.hand],
        "cells": [{k: c.get(k) for k in ("id", "row", "x", "kind", "bonus", "tile", "owner",
                                         "claimed", "reserved", "card")} for c in g.cells.values()],
        "colonies": g.colonies,
        "milestones": [dict(m, owner=g.claimed.get(i)) for i, m in enumerate(g.milestones)],
        "awards": [dict(a, owner=g.funded.get(i)) for i, a in enumerate(g.awards)],
        "awardCost": AWARD_COSTS[min(len(g.funded), 2)],
        "standards": {k: {"name": n, "cost": g.standard_cost(viewer, k)} for k, (n, _) in STANDARDS.items()},
        "decision": decision, "actions": actions, "stats": g.stats if g.over else None, "log": g.log[-120:], "map": g.board["name"]}


def catalog():
    """Ce qu'on peut choisir avant la partie : cartes à bannir, jalons et récompenses."""
    goals = load("objectifs")
    return {"goals": goals, "cards": [{"name": c["name"], "kind": kind, "type": c["type"], "tags": c.get("tags", []), "cost": c.get("cost"),
             "text": texts.card_text(c)}
            for kind, file in (("corporations", "corporations"), ("preludes", "preludes"), ("cartes", "cartes"))
            for c in sorted(load(file), key=lambda c: c["name"])]}

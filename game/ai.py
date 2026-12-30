"""Adversaire automatique qui joue comme un joueur : il a une main, une corporation, et paie ses cartes.

Pour chaque coup, il copie la partie, essaie les actions possibles et note la situation obtenue, en points de victoire.
Il ne triche pas : dans ces copies, la pioche et la main des autres sont remélangées au hasard.
Ses coups sont enregistrés comme ceux d'un joueur, donc une sauvegarde se rejoue sans refaire de calcul."""
import math
import random
import time
from copy import deepcopy

from engine import RES, discounts, special_actions
from texts import SPECIAL

LEVELS = {"easy": "facile", "normal": "normal", "hard": "difficile"}
NOISE = {"easy": 2.0, "normal": .7, "hard": 0}  # erreur de jugement, en points
DEPTH = 4                                        # coups enchaînés que « difficile » anticipe

# Réglages de la note, ajustés en faisant jouer l'IA contre elle-même.
WEIGHTS = {
    "money_end": .085,   # valeur d'1 M€ en points, à la dernière génération
    "money_gen": .017,   # et par génération restante : l'argent du début en rapporte d'autre
    "idle": .6,          # part de sa valeur que perd l'argent au-delà de 45 M€ : il dort
    "hand": .5,          # part de la valeur d'une carte tant qu'elle est en main
    "rival": 1.0,        # poids de l'avance des adversaires
    "action": .8,        # part de la valeur des actions de cartes qu'on espère vraiment utiliser
    "effect": .5,        # M€ par génération d'un effet permanent
    "goal": 1.2,         # intérêt de s'approcher d'un jalon
    "buy": 1.0,          # exigence à l'achat des cartes
    "close": .3,         # envie de finir la partie quand elle mène
    "floor": .3,         # générations restantes au minimum, tant que Mars n'est pas prête
    "pace": .8,          # vitesse supposée de la terraformation
}
UNIT = {"megacredits": 1, "steel": 1.6, "titanium": 2.6, "plants": 2.1, "energy": 1.1, "heat": .9}


# ------------------------------------------------------------------ copies de la partie
def quiet(g):
    """Rien en attente : la partie peut être copiée."""
    return not g.queue and not any(p.first_actions for p in g.players)


def clone(g, rng):
    memo = {id(g.rng): random.Random(rng.random())}
    if g.turmoil:
        memo[id(g.turmoil.chance)] = memo[id(g.rng)]
    piles = [g.deck, g.discard, g.corp_deck, g.prelude_deck] + [x for p in g.players for x in (p.hand, p.played)]
    for pile in piles:
        for c in pile:
            memo[id(c)] = c  # les cartes ne changent jamais : inutile de les copier
    for p in g.players:
        memo[id(p.corp)] = p.corp
        memo[id(p.first_actions)] = []
    memo[id(g.board)], memo[id(g.beside)] = g.board, g.beside
    memo[id(g.milestones)], memo[id(g.awards)] = g.milestones, g.awards
    log, stats, seen = g.log, g.stats, g._seen
    g.log, g.stats, g._seen = [], [], None
    try:
        new = deepcopy(g, memo)
    finally:
        g.log, g.stats, g._seen = log, stats, seen
    silence(new)
    return new


def silence(g):
    """Dans une copie, le journal ne sert à rien."""
    g.note = lambda *a, **k: None
    g.flush = lambda: None
    g.record = lambda label: None


def hide(g, me, rng):
    """Remélange tout ce que ce joueur ne peut pas voir."""
    others = [q for q in g.players if q is not me]
    pool = g.deck + [c for q in others for c in q.hand]
    rng.shuffle(pool)
    for q in others:
        n = len(q.hand)
        q.hand, pool = pool[:n], pool[n:]
    g.deck = pool
    rng.shuffle(g.prelude_deck)
    if g.turmoil:
        rng.shuffle(g.turmoil.events)


def freeze(g):
    """La copie s'arrête à la fin de l'action essayée."""
    g.advance = lambda: False


# ------------------------------------------------------------------ note d'une situation
def odds(x):
    """Une avance -> une probabilité."""
    return 1 / (1 + math.exp(-max(-30, min(30, x))))


class Judge:
    def __init__(self, weights):
        self.w = weights
        self.worth = {}  # nom de carte -> valeur nette en points, pour la main

    def left(self, g):
        """Générations qui restent après celle-ci (estimation)."""
        steps = sum(map(g.steps_left, ("temperature", "oxygen", "oceans")))
        if steps <= 0:
            return 0
        n, gen, left = len(g.players), g.generation, 0
        while steps > 0 and left < 14:
            pace = (.25 * n + (.32 + .07 * n) * (gen + left) + g.with_venus) * self.w["pace"]
            if steps < pace:
                return max(self.w["floor"], left + steps / pace)
            steps -= pace
            left += 1
        return max(self.w["floor"], left)

    def money(self, left):
        return self.w["money_end"] + self.w["money_gen"] * left

    def income(self, left):
        """Valeur d'1 M€ de production jusqu'à la fin."""
        whole = int(left)
        return sum(self.money(k) for k in range(whole)) + (left - whole) * self.money(whole)

    def unit(self, g, r):
        if r == "heat" and not g.steps_left("temperature"):
            return .1
        if r == "energy" and not g.steps_left("temperature"):
            return .5
        return UNIT[r]

    def gain(self, g, p, b, left):
        """Valeur approchée d'un effet décrit par des données, en points."""
        if not isinstance(b, dict):
            return 0
        c, inc, total = self.money(left), self.income(left), 0
        for kind, v in b.items():
            if kind == "or":
                total += max((self.gain(g, p, x, left) for x in v["behaviors"]), default=0)
            elif kind == "spend":
                total -= sum(self.unit(g, r) * n * c if r in UNIT else 0 for r, n in v.items() if isinstance(n, (int, float)))
            elif kind in ("production", "stock"):
                for r, n in v.items():
                    if r in UNIT:
                        n = n if isinstance(n, (int, float)) else 2
                        total += self.unit(g, r) * n * (inc if kind == "production" else c)
            elif kind == "tr":
                total += (v if isinstance(v, (int, float)) else 2) * (1 + inc)
            elif kind == "global":
                for name, n in v.items():
                    if isinstance(n, (int, float)) and n > 0 and g.can_progress(name):
                        total += n * (1 + inc)
            elif kind == "ocean":
                total += (1 + inc + 3 * c) * (v.get("count", 1) if isinstance(v, dict) else 1) * (g.steps_left("oceans") > 0)
            elif kind == "greenery":
                total += 2 + (g.steps_left("oxygen") > 0) * (1 + inc)
            elif kind == "city":
                total += 2.2 + 3 * c
            elif kind == "drawCard":
                n = v if isinstance(v, int) else v.get("count", 1) if isinstance(v, dict) else 1
                n = n if isinstance(n, int) else 1
                if isinstance(v, dict):
                    n = 1.3 * v["keep"] if "keep" in v else .4 if v.get("pay") else n
                total += 3.5 * c * n
            elif kind == "colonies":
                total += 1.5 + 3 * c
            elif kind == "turmoil":
                total += .8
            elif kind in ("addResources", "addResourcesToAnyCard"):
                n = v if isinstance(v, int) else v.get("count", 1) if isinstance(v, dict) else 1
                total += .3 * (n if isinstance(n, int) else 1)
            elif kind in ("removeAnyPlants", "decreaseAnyProduction"):
                total += .5
        return total

    def per_resource(self, card):
        """Points par ressource posée sur la carte."""
        v = card.get("victoryPoints")
        if isinstance(v, dict) and "resourcesHere" in v:
            return v.get("each", 1) / v.get("per", 1)
        return .25 if card.get("resourceType") else 0

    def action(self, g, p, card, left):
        """Valeur d'une utilisation de l'action d'une carte."""
        a = card.get("action")
        if a is None:
            return 2.2 * self.money(left) if card["name"] in special_actions() else 0
        best = 0
        for x in a["or"]["behaviors"] if "or" in a else [a]:
            v = self.gain(g, p, {k: y for k, y in x.items() if k != "addResources"}, left / 2)
            if isinstance(x.get("addResources"), int):
                v += x["addResources"] * self.per_resource(card)
            best = max(best, v)
        return best

    def card_lasting(self, g, p, card, left):
        """Ce que la carte rapportera plus tard : actions et effets permanents."""
        c = self.money(left / 2)
        total = 0
        if card["type"] != "event":
            uses = left + (card["name"] not in p.used and not p.passed)
            total += self.w["action"] * uses * self.action(g, p, card, left)
            for d in discounts(card):
                total += d["amount"] * (.45 if d.get("tag") else 1.8) * left * c * .7
            if "Effet" in SPECIAL.get(card["name"], ""):
                total += self.w["effect"] * 3 * left * c
            if card.get("behavior") and {"steelValue", "titaniumValue"} & set(card["behavior"]):
                total += 1.2 * left * c
            total += .12 * len(card.get("tags", [])) * min(1, left / 4)
            if isinstance(card.get("victoryPoints"), dict) and "tag" in card["victoryPoints"]:
                total += .35 * left  # points par badge jovien : d'autres viendront
            here = p.card_resources(card)
            if here:
                per = self.per_resource(card)
                total += here * per - g.card_points(p, card) if isinstance(card.get("victoryPoints"), dict) else here * per * c * 4
        return total

    def goals(self, g, p, left):
        total = 0
        if len(g.claimed) < 3:
            for i, m in enumerate(g.milestones):
                if i not in g.claimed:
                    share = min(1, max(0, g.measure(p, m["counter"])) / m["min"])
                    total += self.w["goal"] * (1.8 if share == 1 else share ** 3)
        for i in g.funded:
            values = [g.measure(q, g.awards[i]["counter"]) for q in g.players]
            mine = values[p.index]
            lead = mine - max(v for j, v in enumerate(values) if j != p.index)
            total += 5 * odds((lead + .25) / (.25 + .12 * max(0, *values) * min(1, left / 3) + .25 * left))
        return total

    def side(self, g, p, mine, left):
        """Points d'un joueur, présents et à venir."""
        c, inc = self.money(left), self.income(left)
        parts = g.score(p)
        total = parts["total"] - parts["Récompenses"] + self.goals(g, p, left)
        over = left == 0 and p.passed  # plus rien à dépenser, sauf les plantes
        for r in RES:
            if r == "plants":
                worth = 2.3 / 8 if left == 0 else UNIT[r] * c
                n = p.res[r]
                if left == 0:
                    n += p.prod[r]
                    worth = 1.3 / g.plant_cost(p) if over or not g.steps_left("oxygen") else worth
                    n = n // g.plant_cost(p) * g.plant_cost(p) + .3 * (n % g.plant_cost(p)) if not over else \
                        n // g.plant_cost(p) * g.plant_cost(p)
                total += n * worth
            elif r == "megacredits":
                if not over:
                    total += c * (p.res[r] - self.w["idle"] * max(0, p.res[r] - 45))
            elif not over:
                total += p.res[r] * self.unit(g, r) * c * (.6 if left == 0 and r != "heat" else 1)
            total += p.prod[r] * self.unit(g, r) * inc
        total += p.tr * inc
        for card in p.played:
            total += self.card_lasting(g, p, card, left)
        if mine:
            if not over:
                default = 3.5 * c / self.w["hand"]
                total += sum(max(c, self.w["hand"] * self.worth.get(x["name"], default)) for x in p.hand)
        else:
            total += len(p.hand) * 4 * c
        for cell in g.cells.values():  # une ville attend des forêts autour d'elle
            if cell["owner"] == p.index and cell["tile"] in ("city", "capital"):
                free = sum(n["tile"] is None and n["kind"] != "ocean" for n in g.neighbours(cell))
                total += .3 * free * min(1, left / 5)
        if g.with_colonies:
            total += 1.5 * c * left * .5 * g.colony_count(p.index) + 5 * c * left * .6 * (p.fleets - 1)
        if g.turmoil:
            total += .4 * g.turmoil.influence(p) * min(1, left)
        return total

    def value(self, g, me):
        left = self.left(g)
        mine = self.side(g, me, True, left)
        others = [self.side(g, q, False, left) for q in g.players if q is not me]
        if not others:
            return mine
        now = [g.score(q)["total"] for q in g.players]
        lead = now[me.index] - max(x for i, x in enumerate(now) if i != me.index)
        steps = sum(map(g.steps_left, ("temperature", "oxygen", "oceans")))
        mine -= self.w["close"] * math.tanh(lead / 15) * steps  # en tête : finir ; en retard : faire durer
        return mine - self.w["rival"] * (.7 * max(others) + .3 * sum(others) / len(others))

    # -------------------------------------------------------------- choix rapides
    def cell(self, g, p, cell, title, left):
        """Intérêt d'une case, en M€."""
        point = 1 / self.money(left)
        v = sum({"card": 3.5, "ocean": 8, "temperature": 9, "colony": 9, "any": 1.8, "delegate": 3}.get(b, UNIT.get(b, 0)) for b in cell["bonus"]) if cell["tile"] is None else 0
        around = list(g.neighbours(cell))
        v += 2 * sum(n["tile"] == "ocean" for n in around)
        t = title.lower()
        if "ville" in t:
            v += point * sum(n["tile"] == "greenery" for n in around)
            v += .3 * point * min(1, left / 5) * sum(n["tile"] is None and n["kind"] != "ocean" for n in around)
        elif "forêt" in t:
            for n in around:
                if n["tile"] in ("city", "capital"):
                    v += point if n["owner"] == p.index else -.5 * point
                elif n["tile"] is None and n["kind"] != "ocean":
                    v += .4
        elif "océan" not in t:
            v -= .3 * sum(n["tile"] in ("city", "capital") and n["owner"] == p.index for n in around) * point
        return v

    def label(self, p, text):
        """Une attaque vise un autre ; à défaut, le premier choix."""
        if any(s in text for s in (" : -", " perd", "Voler", "Retirer")):
            return -1 if text.startswith(p.name) else 1
        return 0

    def ranked(self, g, d, left):
        """Les options, de la meilleure à la moins bonne, sans simulation."""
        p, rows = d.player, []
        for i, o in enumerate(d.options):
            if "space" in o:
                v = self.cell(g, p, g.cells[o["space"]], d.title, left)
            elif "card" in o:
                v = self.worth.get(o["card"]["name"], self.static(g, p, o["card"], left))
            else:
                v = self.label(p, o["label"])
            rows.append((-v, i))
        rows.sort()
        return [(i, -v) for v, i in rows]

    def quick(self, g, d):
        """Répond à une décision sans simulation."""
        left = self.left(g)
        rows = self.ranked(g, d, left)
        c = self.money(left) * (1 - self.w["idle"] * (d.player.res["megacredits"] > 57))
        t = d.title.lower()
        if d.kind != "cards":
            return [i for i, _ in rows[:max(d.min, 1)]]
        if "vendez" in t or "défauss" in t:  # on se sépare des moins utiles
            rows.reverse()
            n = d.min if "vendez" not in t and "2 m€" not in t else max(d.min, sum(v < 1.2 * c for _, v in rows))
            if "mars university" in t and rows and rows[0][1] < 2.5 * c:
                n = 1
            return [i for i, _ in rows[:min(n, d.max)]]
        if "achete" in t:
            keep = [i for k, (i, v) in enumerate(rows)
                    if v * .75 * .95 ** (len(d.player.hand) + k) > 3 * c * self.w["buy"]]
            return keep[:d.max] if len(keep) >= d.min else [i for i, _ in rows[:d.min]]
        if d.min < d.max:  # facultatif
            return [i for i, v in rows if v > 12 * c * ("12 m€" in t)][:d.max]
        return [i for i, _ in rows[:d.min]]

    def static(self, g, p, card, left):
        """Valeur nette d'une carte sans l'essayer."""
        v = self.gain(g, p, card.get("behavior") or {}, left) + self.card_lasting(g, p, card, left)
        vp = card.get("victoryPoints")
        v += vp if isinstance(vp, (int, float)) else 0
        if "global" not in (card.get("behavior") or {}) and not card.get("behavior") and card["name"] in SPECIAL:
            v += 3 * self.money(left)
        if card["type"] == "corporation":
            return v + card["startingMegaCredits"] * self.money(left)
        return v - g.cost(p, card) * self.money(left) if card.get("cost") is not None else v


# ------------------------------------------------------------------ le joueur
class Brain:
    def __init__(self, level="normal", weights=None, budget=2.5, rng=None):
        self.level, self.budget = level, budget
        self.rng = rng or random.Random()
        self.judge = Judge(dict(WEIGHTS, **(weights or {})))
        self.stamp = None

    # g : la vraie partie ; sandbox() : une copie arrêtée au moment présent, qu'on peut modifier
    def decide(self, g, seat, sandbox):
        """Le coup à jouer : ("answer", choix) ou ("act", action)."""
        d = g.pending_for(seat)
        if d and d.min == d.max == len(d.options):
            return "answer", list(range(len(d.options)))
        self.value_hand(g, seat, sandbox, d)
        return ("answer", self.choose(g, seat, d, sandbox)) if d else ("act", self.act(g, seat, sandbox))

    def value_hand(self, g, seat, sandbox, d):
        """Estime les cartes en main et celles qu'on propose, en les essayant dans une copie."""
        p = g.players[seat]
        stamp = (g.generation, g.stage, len(p.played))
        if stamp[:2] != (self.stamp or (0, 0))[:2]:
            self.judge.worth = {}
        self.stamp = stamp
        offered = [o["card"] for o in d.options if "card" in o] if d else []
        new = [c for c in p.hand + offered if c["name"] not in self.judge.worth]
        if not new:
            return
        base = sandbox()
        base.queue.clear()
        base.stage = "actions"
        base.active = seat
        me = base.players[seat]
        if p.preview:  # au départ : la corporation et les préludes déjà choisis comptent
            for c in p.preview:
                self.lay(base, me, c)
        elif g.stage == "setup" and not me.played:
            me.res["megacredits"] = max(me.res["megacredits"], 40)
        for p2 in base.players:
            p2.first_actions = []
        for c in new:
            self.judge.worth[c["name"]] = self.try_card(base, seat, c)

    def lay(self, g, p, card):
        """Met une carte en jeu dans une copie et répond vite à ce qu'elle demande."""
        freeze(g)
        if card["type"] in ("corporation", "prelude"):
            p.res["megacredits"] += card.get("startingMegaCredits", 0)
        g._collect(lambda: g.put_in_play(p, card))
        if card.get("firstAction"):
            g._collect(lambda: g.apply_behavior(p, card, card["firstAction"]))
        g.run()
        self.settle(g)

    def settle(self, g):
        for _ in range(60):
            d = g.pending()
            if not d:
                return
            g.answer(self.judge.quick(g, d))

    def try_card(self, base, seat, card):
        left = self.judge.left(base)
        g = clone(base, self.rng)
        p = g.players[seat]
        hide(g, p, self.rng)
        p.hand = []
        before = self.judge.value(g, p)
        cost = g.cost(p, card) if card.get("cost") is not None else 0
        try:
            self.lay(g, p, card)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return self.judge.static(base, base.players[seat], card, left)
        paid = cost
        for r, tag in (("steel", "building"), ("titanium", "space")):  # du métal déjà là : la carte coûte moins
            if tag in card.get("tags", []) and cost:
                have = base.players[seat]
                paid -= .25 * min(cost, 2.4 * (have.res[r] + have.prod[r]))
        v = self.judge.value(g, p) - before - paid * self.judge.money(left)
        if card["name"] == "Beginner Corporation":
            v += 15 * self.judge.money(left)
        return v * self.reachable(base, base.players[seat], card, left)

    def reachable(self, g, p, card, left):
        """Un prérequis manqué annule la carte ; un prérequis lointain la rend moins utile."""
        if not card.get("requirements") or g.requirement_ok(p, card):
            return 1
        for r in card["requirements"]:
            if r.get("max") and any(k in r and getattr(g, k) > r[k] for k in ("temperature", "oxygen", "oceans", "venus")):
                return 0
            for k, (low, high, _) in g.limits.items():
                if k in r and not r.get("max"):
                    return max(.15, .85 - 1.1 * (r[k] - getattr(g, k)) / (high - low))
            if "tag" in r:
                return max(.1, .75 - .22 * (r.get("count", 1) - p.tags(r["tag"], wild=True)))
        return .45 if left > 1 else .1

    # -------------------------------------------------------------- décisions
    def attempt(self, base, seat, move):
        """Note obtenue en jouant ce coup dans une copie, et la copie."""
        g = base()
        me = g.players[seat]
        freeze(g)
        try:
            move(g)
            self.settle(g)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return -1e9
        v = self.judge.value(g, me)
        return v + self.rng.gauss(0, NOISE[self.level])

    def choose(self, g, seat, d, sandbox):
        judge = self.judge
        if d.kind == "cards" and (d.max > 1 or d.min == 0 or g.stage in ("setup", "research")):
            return self.pick_cards(g, d)
        rows = judge.ranked(g, d, judge.left(g))[:7 if d.kind == "space" else 12]
        if len(rows) == 1 or g.stage == "setup" and d.kind == "cards":
            return [rows[0][0]]
        best = max(rows, key=lambda r: self.attempt(sandbox, seat, lambda s: s.answer([r[0]], seat)))
        return [best[0]]

    def pick_cards(self, g, d):
        picks = self.judge.quick(g, d)
        if "budget" in d.title:  # au départ : garder de quoi jouer
            cards = [d.options[i]["card"] for i in picks]
            money, kept = sum(c.get("startingMegaCredits", 0) for c in d.player.preview), []
            for i, c in zip(picks, cards):
                if len(kept) < 3 or money - 3 * (len(kept) + 1) > 12 + 3 * len(kept):
                    kept.append(i)
            return kept[:6]
        return picks

    def act(self, g, seat, sandbox):
        p = g.players[seat]
        actions = [a for a in g.turn_actions() if a.get("key") != "sell"]
        rest = next(a for a in actions if a["type"] == ("end" if p.actions_done else "pass"))
        tries = [a for a in actions if a["type"] not in ("pass", "end")]
        if not tries:
            return self.last_sale(g, p) or {"type": "pass"}
        stay = self.attempt(sandbox, seat, lambda s: setattr(s.players[seat], "passed", True))
        scored = [(self.attempt(sandbox, seat, lambda s, a=a: s.act(a)), i) for i, a in enumerate(tries)]
        scored.sort(reverse=True)
        if self.level == "hard" and len(scored) > 1:
            scored = self.ahead(sandbox, seat, tries, scored)
        value, i = scored[0]
        if value > stay + .02:
            return tries[i]
        if len(tries) and rest["type"] == "end":
            return {"type": "pass"}
        return self.last_sale(g, p) or rest

    def last_sale(self, g, p):
        """Dernière génération : vendre ses cartes si cela paie un dernier projet."""
        if not g.terraformed() or not p.hand:
            return None
        total = g.money(p) + len(p.hand)
        sale = {"type": "standard", "key": "sell"}
        if total >= g.standard_cost(p, "greenery") and g.spaces_for(p, "greenery") and sale in g.turn_actions():
            return sale
        return None

    def ahead(self, sandbox, seat, tries, scored):
        """Pour les meilleurs coups, cherche aussi le meilleur enchaînement."""
        end, out = time.time() + self.budget, []
        for k, (v, i) in enumerate(scored[:8]):
            if k and (time.time() > end or v < scored[0][0] - 3):
                break
            g = sandbox()
            freeze(g)
            try:
                g.act(tries[i])
                self.settle(g)
                out.append((self.chain(g, seat, DEPTH - 1, end), i))
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                out.append((v, i))
        return sorted(out, reverse=True) or scored

    def chain(self, g, seat, depth, end):
        """Valeur de la situation si l'on enchaîne au mieux."""
        p = g.players[seat]
        best = self.judge.value(g, p)
        if depth == 0 or time.time() > end or g.over or not quiet(g):
            return best
        p.actions_done = 0
        rows = []
        for a in g.turn_actions():
            if a["type"] in ("pass", "end") or a.get("key") == "sell":
                continue
            s = clone(g, self.rng)
            freeze(s)
            try:
                s.act(a)
                self.settle(s)
                rows.append((self.judge.value(s, s.players[seat]), len(rows), s))
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                continue
        rows.sort(key=lambda r: -r[0])
        if rows:
            best = max(best, rows[0][0])
        if depth > 1:
            for v, _, s in rows[:2]:
                best = max(best, self.chain(s, seat, depth - 1, end))
        return best


class Table:
    """Les IA d'une partie, et de quoi essayer leurs coups : une copie récente et les coups joués depuis."""
    def __init__(self, brains, rebuild):
        self.brains = brains      # siège -> Brain
        self.rebuild = rebuild    # rebuild(n) : la partie rejouée jusqu'au n-ième coup
        self.base, self.at = None, 0
        self.strict = False       # tests : ne pas masquer les erreurs
        self.rng = random.Random()

    def mark(self, g, history):
        """À appeler avant chaque coup : garde une copie si la partie est au repos."""
        if quiet(g) and not g.over:
            self.base, self.at = clone(g, self.rng), len(history)

    def sandbox(self, g, history, seat):
        if quiet(g):
            def make():
                s = clone(g, self.rng)
                hide(s, s.players[seat], self.rng)
                return s
            return make
        base, moves = self.base, history[self.at:]
        if base is None or self.at > len(history):
            base, moves = None, history

        def make():
            if base is None:
                s = self.rebuild(moves)
                silence(s)
            else:
                s = clone(base, self.rng)
                s.rng.setstate(base.rng.getstate())
                play(s, moves)
            hide(s, s.players[seat], self.rng)
            return s
        return make

    def move(self, g, history, seat):
        """Fait jouer l'IA de ce siège dans la vraie partie ; renvoie l'entrée d'historique."""
        self.mark(g, history)
        try:
            kind, what = self.brains[seat].decide(g, seat, self.sandbox(g, history, seat))
        except Exception:  # une erreur de calcul ne doit pas bloquer la partie : coup minimal
            d = g.pending_for(seat)
            kind, what = ("answer", list(range(d.min))) if d else ("act", {"type": "pass"})
            if self.strict:
                raise
        if kind == "answer":
            g.answer(what, seat)
            return ["answer", [what, seat] if g.parallel else what]
        g.act(what)
        return ["act", what]


def play(g, moves):
    for kind, value in moves:
        if kind == "answer":
            g.answer(*value) if g.parallel else g.answer(value)
        else:
            g.act(value)

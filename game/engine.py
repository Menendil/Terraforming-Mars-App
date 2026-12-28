"""Moteur de jeu (base + ère corporative + Prélude), solo ou 2 à 5 joueurs.

Règles portées en Python d'après https://github.com/terraforming-mars/terraforming-mars (GPL-3.0).

Le moteur avance par « décisions » : game.pending() renvoie la décision attendue
(qui, quoi, quelles options) et game.answer([indices]) y répond. Un bot ou une
interface n'ont besoin que de ces deux méthodes.
"""
import json
import random
from collections import deque
from pathlib import Path

DATA = Path(__file__).parent / "data"
RES = ["megacredits", "steel", "titanium", "plants", "energy", "heat"]
FR = {"megacredits": "M€", "steel": "acier", "titanium": "titane",
      "plants": "plantes", "energy": "énergie", "heat": "chaleur"}
LIMITS = {"temperature": (-30, 8, 2), "oxygen": (0, 14, 1), "oceans": (0, 9, 1)}
STANDARDS = {"sell": ("Vendre des brevets", 0), "power": ("Centrale électrique", 11),
             "asteroid": ("Astéroïde", 14), "aquifer": ("Aquifère", 18),
             "greenery": ("Forêt", 23), "city": ("Ville", 25)}
AWARD_COSTS = (8, 14, 20)


def load(name):
    with open(DATA / f"{name}.json", encoding="utf-8") as f:
        return json.load(f)


class Decision:
    def __init__(self, player, title, options, then, low=1, high=1, kind="choice", extra=None):
        self.player, self.title, self.options, self.then = player, title, options, then
        self.min, self.max, self.kind, self.extra = low, high, kind, extra or {}


class Player:
    def __init__(self, game, index, name):
        self.game, self.index, self.name = game, index, name
        self.res = dict.fromkeys(RES, 0)
        self.prod = dict.fromkeys(RES, 0)
        self.tr = 20
        self.hand, self.played = [], []  # played : corporation, préludes et cartes
        self.corp = None
        self.used = set()          # actions déjà utilisées cette génération
        self.resources = {}        # nom de carte -> microbes, animaux, etc.
        self.passed = False
        self.actions_done = 0
        self.tr_raised = False
        self.next_discount = 0     # Indentured Workers, Eccentric Sponsor
        self.next_bonus = 0        # Special Design, Ecology Experts
        self.first_actions = []    # actions imposées au premier tour

    def has(self, name):
        return any(c["name"] == name for c in self.played)

    def tags(self, tag, wild=False):
        n = 0
        for c in self.played:
            if c["type"] == "event":
                continue
            n += c.get("tags", []).count(tag)
            if wild and tag != "wild":
                n += c.get("tags", []).count("wild")
        return n

    def events(self):
        return sum(c["type"] == "event" for c in self.played)

    def card_resources(self, card):
        return self.resources.get(card["name"], 0)


class Game:
    def __init__(self, players=("Joueur 1", "Joueur 2"), seed=None, prelude=True, draft=False, parallel=False, banned=(),
                 map="Tharsis", goals="map"):
        if not 1 <= len(players) <= 5:
            raise ValueError("De 1 à 5 joueurs")
        self.parallel = parallel  # un écran par joueur : les choix indépendants se font en même temps
        self.rng = random.Random(seed)
        self.players = [Player(self, i, n) for i, n in enumerate(players)]
        self.solo = len(self.players) == 1
        self.prelude = prelude
        self.draft = draft and not self.solo
        maps = {m["name"]: m for m in load("maps")}
        chance = random.Random(f"mise-en-place {seed}")  # à part : ne change pas la pioche
        if map == "random":
            map = chance.choice(sorted(maps))
        if map not in maps:
            raise ValueError("Carte de Mars inconnue")
        self.board = maps[map]
        width = max(self.board["rows"])
        self.cells = {}
        for s in self.board["spaces"]:
            key = f"{s['row']},{s['col']}"
            self.cells[key] = dict(s, id=key, x=2 * s["col"] + width - self.board["rows"][s["row"]],
                                   tile=None, owner=None, claimed=None)
        self.colonies = []  # villes hors de Mars : {name, owner}
        objectives = load("objectifs")
        self.milestones, self.awards = (self.pick_goals(objectives, kind, goals, chance)
                                        for kind in ("milestones", "awards"))
        self.claimed, self.funded = {}, {}
        self.temperature, self.oxygen, self.oceans = -30, 0, 0
        banned = set(banned)
        cards = [c for c in load("cartes") if c["name"] not in banned]
        if not prelude:
            cards = [c for c in cards if c["set"] != "prelude"]
        self.deck = self.rng.sample(cards, len(cards))
        self.discard = []
        corps = [c for c in load("corporations") if c["name"] not in banned]
        if not prelude:
            corps = [c for c in corps if c["set"] != "prelude"]
        self.corp_deck = self.rng.sample(corps, len(corps))
        preludes = [c for c in load("preludes") if c["name"] not in banned]
        n = len(self.players)
        for have, need, what in ((len(corps), 2 * n, "corporations"), (len(cards), 20 * n, "cartes"),
                                 (len(preludes), 4 * n if prelude else 0, "préludes")):
            if have < need:
                raise ValueError(f"Trop de cartes bannies : il faut au moins {need} {what}")
        self.prelude_deck = self.rng.sample(preludes, len(preludes)) if prelude else []
        self.generation = 1
        self.last_generation = (12 if prelude else 14) if self.solo else None
        self.first = 0
        self.active = 0
        self.over = False
        self.stage = "setup"
        self.stats = []        # relevés pour les courbes de fin de partie : un au départ, puis un par génération
        self.log = []          # journal : une entrée par action, avec ce qu'elle a changé
        self.queue = deque()   # fonctions ou Decision à traiter, dans l'ordre
        self._front = None     # tâches ajoutées par la tâche en cours
        self._seen = self.snapshot()
        self.setup()

    def pick_goals(self, objectives, kind, goals, chance):
        """goals : "map" (ceux de la carte), "random", ou {milestones: [...], awards: [...]}."""
        every = objectives[kind]
        if goals == "random":
            return chance.sample(every, 5)
        if isinstance(goals, dict):
            chosen = [g for g in every if g["name"] in goals.get(kind, [])]
            if len(chosen) != 5:
                raise ValueError("Choisissez exactement 5 jalons et 5 récompenses")
            return chosen
        return [g for g in every if g["map"] == self.board["name"]]

    # ------------------------------------------------------------------ file
    def push(self, item):
        """Ajoute une tâche. Pendant une résolution, elle passe avant le reste."""
        if self._front is None:
            self.queue.append(item)
        else:
            self._front.append(item)

    def later(self, fn, *args, **kw):
        self.push(lambda: fn(*args, **kw))

    def _collect(self, fn):
        previous, self._front = self._front, []
        try:
            fn()
        finally:
            added, self._front = self._front, previous
        self.queue.extendleft(reversed(added))

    def run(self):
        """Avance jusqu'à la prochaine décision ou le prochain tour à jouer."""
        while True:
            while self.queue:
                if isinstance(self.queue[0], Decision):
                    self.flush()
                    return
                self._collect(self.queue.popleft())
            if self.over or not self.advance():
                self.flush()
                return

    def pending(self):
        return self.queue[0] if self.queue else None

    def pending_for(self, seat):
        """Décision que ce joueur peut prendre maintenant (ou None)."""
        for i, d in enumerate(self.queue):
            if not isinstance(d, Decision):
                break
            if d.player.index == seat and (i == 0 or d.extra.get("parallel")):
                return d
            if not d.extra.get("parallel"):
                break
        return None

    @staticmethod
    def check(d, picks):
        """Vérifie des choix sans rien changer à la partie."""
        if d is None:
            raise ValueError("Aucune décision en attente")
        picks = list(picks)
        if (len(set(picks)) != len(picks) or not d.min <= len(picks) <= d.max
                or any(not isinstance(i, int) or not 0 <= i < len(d.options) for i in picks)):
            raise ValueError("Choix invalide")
        return picks

    def followup(self, d):
        """Les préludes qui suivent une corporation : l'écran propose les deux choix ensemble."""
        if d is None or d.extra.get("step") != "corporation":
            return None
        return next((x for x in self.queue if isinstance(x, Decision) and x.player is d.player
                     and x.extra.get("step") == "preludes"), None)

    def answer(self, picks, seat=None):
        d = self.pending() if seat is None else self.pending_for(seat)
        picks = self.check(d, picks)
        self.queue.remove(d)
        self._collect(lambda: d.then([d.options[i] for i in picks]))
        self.run()

    def ask(self, player, title, options, then, low=1, high=1, kind="choice", **extra):
        if options:
            self.push(Decision(player, title, options, then, low, min(high, len(options)), kind, extra))

    def choose(self, player, title, options, auto=True):
        """options : liste de (libellé, fonction)."""
        if not options:
            return
        if auto and len(options) == 1:
            options[0][1]()
            return
        self.ask(player, title, [{"label": lbl, "run": fn} for lbl, fn in options],
                 lambda chosen: chosen[0]["run"]())

    def snapshot(self):
        players = [{"res": dict(p.res), "prod": dict(p.prod), "tr": p.tr, "cards": len(p.hand)}
                   for p in self.players]
        world = {k: getattr(self, k) for k in LIMITS}
        return players, world, {c["id"]: c["tile"] for c in self.cells.values()}

    def flush(self):
        """Attribue à la dernière entrée du journal tout ce qui a changé depuis le précédent relevé."""
        now = self.snapshot()
        before, self._seen = self._seen, now
        if not self.log:
            return
        entry = self.log[-1]

        def add(target, key, amount):
            if amount:
                target[key] = target.get(key, 0) + amount
        for i, (old, new) in enumerate(zip(before[0], now[0])):
            if old == new:
                continue
            d = entry["d"].setdefault(str(i), {})
            for group in ("res", "prod"):
                for k in RES:
                    add(d.setdefault(group, {}), k, new[group][k] - old[group][k])
            add(d, "tr", new["tr"] - old["tr"])
            add(d, "cards", new["cards"] - old["cards"])
        for k in LIMITS:
            add(entry["g"], k, now[1][k] - before[1][k])
        entry["c"] += [k for k, tile in now[2].items() if tile != before[2][k]]

    def note(self, text, p=None, kind="info", card=None):
        self.flush()
        self.log.append({"n": len(self.log), "t": text, "p": None if p is None else p.index,
                         "k": kind, "card": card, "d": {}, "g": {}, "c": []})

    # ------------------------------------------------------------ mise en place
    def setup(self):
        if self.solo:
            self.players[0].tr = 14
            self.neutral_tiles()
        offers = [([self.corp_deck.pop(), self.corp_deck.pop()],
                   [self.prelude_deck.pop() for _ in range(4)] if self.prelude else [])
                  for _ in self.players]
        if not self.draft:
            self.initial_choices(offers, [self.draw(10) for _ in self.players])
        else:  # deux paquets de 5 cartes, draftés l'un après l'autre
            refs = [corps + preludes for corps, preludes in offers]

            def second(first):
                self.draft_cards([self.draw(5) for _ in self.players], refs,
                                 lambda more: self.initial_choices(offers, more), first, step=-1)
            self.draft_cards([self.draw(5) for _ in self.players], refs, second)
        self.run()

    def draft_cards(self, piles, refs, done, picked=None, step=1):
        """Chacun garde 1 carte puis passe son paquet au voisin (step : sens)."""
        picked = picked if picked is not None else [[] for _ in self.players]
        if not any(piles):
            done(picked)
            return
        for p, pile in zip(self.players, piles):
            if len(pile) == 1:
                picked[p.index].append(pile.pop())
                continue

            def keep(sel, pile=pile, p=p):
                pile.remove(sel[0]["card"])
                picked[p.index].append(sel[0]["card"])
            self.ask(p, f"{p.name} : draft, gardez 1 carte (le reste passe au voisin)",
                     [{"card": c} for c in pile], keep, kind="cards",
                     refs=refs[p.index] + picked[p.index], parallel=self.parallel)
        self.later(self.draft_cards, piles[-step:] + piles[:-step], refs, done, picked, step)

    def initial_choices(self, offers, hands):
        chosen = {}

        def corporation(p, corps, cards):
            self.ask(p, f"{p.name} : choisissez votre corporation", [{"card": c} for c in corps],
                     lambda s: chosen.setdefault(p.index, {}).update(corp=s[0]["card"]),
                     kind="cards", refs=cards, parallel=self.parallel, step="corporation")

        def keep_preludes(p, preludes, cards):
            if self.prelude:
                self.ask(p, f"{p.name} : gardez 2 préludes", [{"card": c} for c in preludes],
                         lambda s: chosen[p.index].update(preludes=[o["card"] for o in s]),
                         2, 2, kind="cards", refs=cards, parallel=self.parallel, step="preludes")

        rows = list(zip(self.players, offers, hands))
        if self.parallel:  # tout le monde choisit en même temps
            for p, (corps, _), cards in rows:
                corporation(p, corps, cards)
            for p, (_, preludes), cards in rows:
                keep_preludes(p, preludes, cards)

            def buy():
                for p, _, cards in rows:
                    self.offer_setup_cards(p, cards, chosen)
            self.later(buy)
        else:
            for p, (corps, preludes), cards in rows:
                corporation(p, corps, cards)
                keep_preludes(p, preludes, cards)
                self.later(self.offer_setup_cards, p, cards, chosen)
        self.later(self.start_corporations, chosen)

    def offer_setup_cards(self, p, cards, chosen):
        corp = chosen[p.index]["corp"]
        if corp["name"] == "Beginner Corporation":
            self.discard += cards
            chosen[p.index]["cards"] = []
            return

        def then(sel):
            chosen[p.index]["cards"] = [o["card"] for o in sel]
            self.discard += [c for c in cards if c not in chosen[p.index]["cards"]]
        budget = corp["startingMegaCredits"]
        self.ask(p, f"{p.name} : achetez vos cartes (3 M€ chacune, budget {budget} M€)",
                 [{"card": c} for c in cards], then, 0, min(10, budget // 3), kind="cards",
                 parallel=self.parallel)

    def start_corporations(self, chosen):
        for p in self.players:
            corp = chosen[p.index]["corp"]
            p.corp = corp
            self.note(f"{p.name} joue {corp['name']}", p, "corp", corp["name"])
            p.res["megacredits"] = corp["startingMegaCredits"]
            p.hand += chosen[p.index]["cards"]
            p.res["megacredits"] -= 3 * len(chosen[p.index]["cards"])
            self.later(self.put_in_play, p, corp)
            self.later(self.corp_first_action, p, corp)
        for p in self.players:
            for card in chosen[p.index].get("preludes", []):
                self.later(self.play_prelude, p, card)

    def corp_first_action(self, p, corp):
        first = corp.get("firstAction")
        if first:
            p.first_actions.append(lambda: self.apply_behavior(p, corp, first))
        if corp["name"] == "Vitor" and not self.solo:
            p.first_actions.append(lambda: self.free_award(p))
        if corp["name"] == "Valley Trust" and self.prelude:
            def trust():
                drawn = [self.prelude_deck.pop() for _ in range(min(3, len(self.prelude_deck)))]
                self.ask(p, "Valley Trust : jouez un prélude", [{"card": c} for c in drawn],
                         lambda s: self.play_prelude(p, s[0]["card"]), kind="cards")
            p.first_actions.append(trust)

    def free_award(self, p):
        self.choose(p, "Vitor : financez une récompense gratuite",
                    [(a["name"], lambda i=i: self.fund_award(p, i, free=True))
                     for i, a in enumerate(self.awards) if i not in self.funded], auto=False)

    def neutral_tiles(self):
        for _ in range(2):
            spots = [c for c in self.spaces_for(None, "city") if not c["bonus"]] \
                or self.spaces_for(None, "city")
            city = self.rng.choice(spots)
            city["tile"] = "city"
            city["owner"] = -1
            around = [c for c in self.neighbours(city) if c["tile"] is None and c["kind"] != "ocean"
                      and not c.get("reserved")]
            if around:
                wood = self.rng.choice(around)
                wood["tile"], wood["owner"] = "greenery", -1

    # ------------------------------------------------------------------ pioche
    def draw(self, n):
        out = []
        for _ in range(n):
            if not self.deck:
                self.deck, self.discard = self.discard, []
                self.rng.shuffle(self.deck)
            if not self.deck:
                break
            out.append(self.deck.pop())
        return out

    def draw_matching(self, n, tag):
        out, skipped = [], []
        while len(out) < n:
            got = self.draw(1)
            if not got:
                break
            (out if tag in got[0]["tags"] else skipped).append(got[0])
        self.discard += skipped
        return out

    def draw_to_hand(self, p, spec):
        if isinstance(spec, int):
            p.hand += self.draw(spec)
            return
        count = spec.get("count", 1)
        if "tag" in spec:
            p.hand += self.draw_matching(count, spec["tag"])
            return
        cards = self.draw(count)
        if spec.get("pay"):
            def buy(sel):
                for o in sel:
                    self.pay(p, 3)
                    p.hand.append(o["card"])
                self.discard += [c for c in cards if all(o["card"] is not c for o in sel)]
            self.ask(p, "Acheter cette carte pour 3 M€ ?", [{"card": c} for c in cards], buy,
                     0, 1 if self.money(p) >= 3 else 0, kind="cards")
        elif "keep" in spec:
            def keep(sel):
                p.hand.extend(o["card"] for o in sel)
                self.discard += [c for c in cards if all(o["card"] is not c for o in sel)]
            k = min(spec["keep"], len(cards))
            self.ask(p, f"Gardez {k} carte(s)", [{"card": c} for c in cards], keep, k, k, kind="cards")
        else:
            p.hand += cards

    # ----------------------------------------------------------------- plateau
    def neighbours(self, cell):
        for dr, dx in ((0, -2), (0, 2), (-1, -1), (-1, 1), (1, -1), (1, 1)):
            for other in self.cells.values():
                if other["row"] == cell["row"] + dr and other["x"] == cell["x"] + dx:
                    yield other

    def spaces_for(self, p, where):
        """where : ocean, land, city, greenery, isolated, volcanic, ocean_greenery."""
        index = p.index if p else None

        def free(c):
            # Case « océan à 6 M€ » (Hellas) : il faut pouvoir payer.
            if p and "ocean" in c["bonus"] and self.oceans < 9 and self.money(p) < 6:
                return False
            return (c["tile"] is None and not c.get("reserved")
                    and c["claimed"] in (None, index))
        cells = [c for c in self.cells.values() if free(c)]
        if where in ("ocean", "ocean_greenery"):
            return [c for c in cells if c["kind"] == "ocean"]
        land = [c for c in cells if c["kind"] != "ocean"]
        if where == "volcanic":
            volcanic = [c for c in self.cells.values() if c["kind"] == "volcanic"]
            return [c for c in land if c["kind"] == "volcanic" or not volcanic]
        if where == "city":
            return [c for c in land if not any(n["tile"] in ("city", "capital")
                                               for n in self.neighbours(c))]
        if where == "isolated":
            return [c for c in land if not any(n["tile"] for n in self.neighbours(c))]
        if where == "greenery":
            near = [c for c in land if any(n["owner"] == index and n["tile"] != "ocean"
                                           for n in self.neighbours(c))]
            return near or land
        return land

    def place(self, p, tile, spaces, title, after=None):
        """Demande au joueur une case parmi spaces, puis pose la tuile."""
        def then(sel):
            cell = self.cells[sel[0]["space"]]
            self.put_tile(p, cell, tile)
            if after:
                after(cell)
        spaces = list(spaces)
        self.ask(p, title, [{"space": c["id"]} for c in spaces], then, kind="space")

    def place_ocean(self, p, where="ocean", after=None):
        if self.oceans >= 9:
            return
        self.place(p, "ocean", self.spaces_for(p, where), "Posez un océan", after)

    def place_city(self, p, spaces=None, title="Posez une ville"):
        self.place(p, "city", self.spaces_for(p, "city") if spaces is None else spaces, title)

    def place_greenery(self, p, where="greenery"):
        spaces = self.spaces_for(p, where) or self.spaces_for(p, "greenery")
        self.place(p, "greenery", spaces, "Posez une forêt")

    def put_tile(self, p, cell, tile):
        labels = {"ocean": "un océan", "city": "une ville", "greenery": "une forêt"}
        self.note(f"{p.name} pose {labels.get(tile, 'une tuile spéciale')}", p, tile)
        cell["tile"] = tile
        cell["owner"] = None if tile == "ocean" else p.index
        cell["claimed"] = None
        if self.stage != "final_greenery":
            for b in cell["bonus"]:
                if b == "card":
                    p.hand += self.draw(1)
                elif b == "ocean":
                    if self.oceans < 9:
                        self.pay(p, 6)
                        self.later(self.place_ocean, p)
                else:
                    p.res[b] += 1
        else:
            for b in cell["bonus"]:
                if b == "plants":
                    p.res["plants"] += 1
        p.res["megacredits"] += 2 * sum(n["tile"] == "ocean" for n in self.neighbours(cell))
        self.on_tile(p, cell, tile)
        if tile == "ocean":
            self.raise_global(p, "oceans", 1)
        if tile == "greenery":
            self.raise_global(p, "oxygen", 1)

    def on_tile(self, active, cell, tile):
        if active and cell is not None and active.has("Mining Guild") \
                and {"steel", "titanium"} & set(cell["bonus"]):
            active.prod["steel"] += 1
        for q in self.players:
            if tile == "ocean" and q.has("Arctic Algae"):
                q.res["plants"] += 2
            if tile == "greenery" and q is active and q.has("Herbivores"):
                self.add_resource(q, "Herbivores", 1)
            if tile in ("city", "capital"):
                if q.has("Immigrant City"):
                    q.prod["megacredits"] += 1
                if q.has("Pets"):
                    self.add_resource(q, "Pets", 1)
                if q.has("Rover Construction"):
                    q.res["megacredits"] += 2
                if q.has("Tharsis Republic"):
                    if q is active:
                        q.res["megacredits"] += 3
                    if cell is not None:
                        q.prod["megacredits"] += 1

    def add_colony(self, p, name):
        self.colonies.append({"name": name, "owner": p.index})
        self.on_tile(p, None, "city")

    def cities(self, owner=None, on_mars=False):
        n = sum(c["tile"] in ("city", "capital") and (owner is None or c["owner"] == owner)
                for c in self.cells.values())
        if not on_mars:
            n += sum(owner is None or c["owner"] == owner for c in self.colonies)
        return n

    def greeneries(self, owner):
        return sum(c["tile"] == "greenery" and c["owner"] == owner for c in self.cells.values())

    # ---------------------------------------------------------- paramètres
    def raise_tr(self, p, n):
        if n > 0:
            p.tr += n
            p.tr_raised = True

    def raise_global(self, p, name, steps):
        low, high, size = LIMITS[name]
        for _ in range(steps):
            value = getattr(self, name)
            if value >= high:
                return
            value += size
            setattr(self, name, value)
            if self.stage == "final_greenery":
                continue
            self.raise_tr(p, 1)
            if name == "temperature":
                if value in (-24, -20):
                    p.prod["heat"] += 1
                if value == 0:
                    self.later(self.place_ocean, p)
            if name == "oxygen" and value == 8:
                self.raise_global(p, "temperature", 1)

    def terraformed(self):
        return self.temperature >= 8 and self.oxygen >= 14 and self.oceans >= 9

    # ------------------------------------------------------------- paiement
    def money(self, p):
        return p.res["megacredits"] + (p.res["heat"] if p.has("Helion") else 0)

    def values(self, p):
        steel = 2 + sum(c.get("behavior", {}).get("steelValue", 0) for c in p.played)
        titanium = 3 + sum(c.get("behavior", {}).get("titaniumValue", 0) for c in p.played)
        return {"steel": steel, "titanium": titanium}

    def cost(self, p, card):
        total = card.get("cost", 0) - p.next_discount
        for c in p.played:
            d = c.get("cardDiscount")
            if not d:
                continue
            tag = d.get("tag")
            if d.get("per") == "card" or not tag:
                if not tag or tag in card["tags"]:
                    total -= d["amount"]
            else:
                total -= d["amount"] * card["tags"].count(tag)
        return max(0, total)

    def payment(self, p, cost, steel=False, titanium=False, reserve_heat=0, wanted=None):
        """Renvoie {ressource: quantité} ou None. wanted fixe acier/titane/chaleur."""
        values, pay, left = self.values(p), {}, cost
        heat = max(0, p.res["heat"] - reserve_heat) if p.has("Helion") else 0
        if wanted is not None:
            for res, ok in (("steel", steel), ("titanium", titanium), ("heat", p.has("Helion"))):
                n = int(wanted.get(res, 0))
                if n < 0 or (n and not ok) or n > (heat if res == "heat" else p.res[res]):
                    return None
                pay[res] = n
                left -= n * values.get(res, 1)
            left = max(0, left)
        else:
            usable = [r for r, ok in (("steel", steel), ("titanium", titanium)) if ok]
            for res in usable:
                pay[res] = min(p.res[res], left // values[res])
                left -= pay[res] * values[res]
            for res in usable:  # compléter en perdant un peu de valeur si besoin
                while left > p.res["megacredits"] and pay[res] < p.res[res]:
                    pay[res] += 1
                    left = max(0, left - values[res])
            if left > p.res["megacredits"]:
                pay["heat"] = min(heat, left - p.res["megacredits"])
                left -= pay["heat"]
        if left > p.res["megacredits"]:
            return None
        pay["megacredits"] = left
        return pay

    def spend(self, p, pay):
        for r, n in pay.items():
            p.res[r] -= n

    def pay(self, p, amount, **kw):
        payment = self.payment(p, amount, **kw)
        if payment is None:
            raise ValueError("Pas assez de ressources")
        self.spend(p, payment)

    # ------------------------------------------------------------ comptages
    def count(self, p, spec):
        """Valeur d'un montant : nombre fixe ou {tag|cities|eventsPlayed, per, others, all}."""
        if isinstance(spec, int):
            return spec
        if "tag" in spec:
            if spec.get("others"):
                n = sum(q.tags(spec["tag"]) for q in self.players if q is not p)
            else:
                n = p.tags(spec["tag"], wild=True)
        elif "cities" in spec:
            n = self.cities(on_mars=spec["cities"].get("where") == "onmars")
        elif "eventsPlayed" in spec:
            n = sum(q.events() for q in self.players)
        else:
            raise ValueError(f"Montant inconnu : {spec}")
        return n // spec.get("per", 1)

    # ------------------------------------------------------- ressources de cartes
    def add_resource(self, p, name, n):
        p.resources[name] = max(0, p.resources.get(name, 0) + n)

    def holders(self, p, rtype, minimum=0, any_type=False):
        return [c for c in p.played if c.get("resourceType")
                and (any_type or c["resourceType"] == rtype) and p.card_resources(c) >= minimum]

    def add_to_any(self, p, spec, card=None):
        rtype, n = spec.get("type"), spec.get("count", 1)
        cards = self.holders(p, rtype, spec.get("min", 0), any_type=rtype is None)
        self.choose(p, f"Ajouter {n} ressource(s) à quelle carte ?",
                    [(c["name"], lambda c=c: self.add_resource(p, c["name"], n)) for c in cards])

    def removable(self, p, rtype):
        """Cartes dont on peut retirer une ressource : (propriétaire, carte)."""
        out = []
        for q in self.players:
            if q is not p and rtype in ("Animal", "Microbe") and q.has("Protected Habitats"):
                continue
            out += [(q, c) for c in self.holders(q, rtype, 1) if c["name"] != "Pets"]
        return out

    # ------------------------------------------------------------- attaques
    def production_targets(self, p, res, n):
        if self.solo:
            return [None]
        floor = -5 if res == "megacredits" else 0
        return [q for q in self.players if q.prod[res] - n >= floor]

    def decrease_production(self, p, res, n, steal=False):
        def hit(q):
            if q is not None:
                q.prod[res] -= n
                self.note(f"{q.name} perd {n} production de {FR[res]}", q, "attack")
        self.choose(p, f"Qui perd {n} production de {FR[res]} ?",
                    [(q.name if q else "Adversaire neutre", lambda q=q: hit(q))
                     for q in self.production_targets(p, res, n)])

    def plant_targets(self, p):
        return [q for q in self.players if q.res["plants"] > 0
                and (q is p or not q.has("Protected Habitats"))]

    def remove_plants(self, p, n):
        def hit(q):
            lost = min(n, q.res["plants"])
            q.res["plants"] -= lost
            self.note(f"{q.name} perd {lost} plantes", q, "attack")
        options = [(f"{q.name} : -{min(n, q.res['plants'])} plantes", lambda q=q: hit(q))
                   for q in self.plant_targets(p) if q is not p]
        if options:
            self.choose(p, "Retirer des plantes ?", options + [("Ne rien retirer", lambda: None)])

    # --------------------------------------------------------- comportements
    def can_behavior(self, p, card, b):
        if "or" in b:
            return any(self.can_behavior(p, card, x) for x in b["or"]["behaviors"])
        for res, v in b.get("production", {}).items():
            n = self.count(p, v)
            floor = -5 if res == "megacredits" else 0
            if n < 0 and p.prod[res] + n < floor:
                return False
        for res, v in b.get("stock", {}).items():
            n = self.count(p, v)
            if n < 0 and p.res[res] + n < 0:
                return False
        d = b.get("decreaseAnyProduction")
        if d and not self.production_targets(p, d["type"], d["count"]):
            return False
        if "greenery" in b:
            where = "ocean_greenery" if b["greenery"].get("on") == "ocean" else "greenery"
            if not self.spaces_for(p, where):
                return False
        if "city" in b and "space" not in b["city"]:
            if not self.spaces_for(p, b["city"].get("on", "city")):
                return False
        if "tile" in b:
            on = {"city": "city", "volcanic": "volcanic", "ocean": "ocean",
                  "isolated": "isolated"}.get(b["tile"]["on"], "land")
            if not self.spaces_for(p, on):
                return False
        add = b.get("addResourcesToAnyCard")
        if isinstance(add, dict) and add.get("mustHaveCard"):
            if not self.holders(p, add.get("type"), add.get("min", 0), any_type="type" not in add):
                return False
        return True

    def apply_behavior(self, p, card, b):
        """Applique les effets décrits dans le JSON."""
        if "or" in b:
            options = [(describe_behavior(x), lambda x=x: self.apply_behavior(p, card, x))
                       for x in b["or"]["behaviors"] if self.can_behavior(p, card, x)]
            self.choose(p, f"{card['name']} : choisissez", options)
            return
        for res, v in b.get("production", {}).items():
            p.prod[res] = max(-5 if res == "megacredits" else 0, p.prod[res] + self.count(p, v))
        for res, v in b.get("stock", {}).items():
            p.res[res] = max(0, p.res[res] + self.count(p, v))
        for name, steps in b.get("global", {}).items():
            self.raise_global(p, name, steps)
        self.raise_tr(p, b.get("tr", 0))
        if "ocean" in b:
            where = "land" if b["ocean"].get("on") == "land" else "ocean"
            for _ in range(b["ocean"].get("count", 1)):
                self.later(self.place_ocean, p, where)
        if "greenery" in b:
            where = "ocean_greenery" if b["greenery"].get("on") == "ocean" else "greenery"
            self.later(self.place_greenery, p, where)
        if "city" in b:
            spec = b["city"]
            if "space" in spec:
                self.add_colony(p, card["name"])
            else:
                self.later(lambda: self.place_city(p, self.spaces_for(p, spec.get("on", "city"))))
        if "tile" in b:
            spec = b["tile"]
            tile = "capital" if spec["type"] == 3 else "special"
            on = {"city": "city", "volcanic": "volcanic", "ocean": "ocean",
                  "isolated": "isolated"}.get(spec["on"], "land")

            def mark(cell, name=card["name"]):
                cell["card"] = name
            self.later(lambda: self.place(p, tile, self.spaces_for(p, on),
                                          f"Posez la tuile de {card['name']}", mark))
        if "drawCard" in b:
            self.later(self.draw_to_hand, p, b["drawCard"])
        d = b.get("decreaseAnyProduction")
        if d:
            self.later(self.decrease_production, p, d["type"], d["count"])
        if b.get("removeAnyPlants"):
            self.later(self.remove_plants, p, b["removeAnyPlants"])
        if b.get("addResources"):
            self.add_resource(p, card["name"], b["addResources"])
        add = b.get("addResourcesToAnyCard")
        for spec in add if isinstance(add, list) else [add] if add else []:
            self.later(self.add_to_any, p, spec, card)

    # ------------------------------------------------------------ jouer une carte
    def requirement_ok(self, p, card):
        bonus = sum(c.get("requirementBonus", {}).get("steps", 0) for c in p.played
                    if not c.get("requirementBonus", {}).get("nextCardOnly")) + p.next_bonus
        deficit = 0  # badges manquants, comblés par les badges joker
        for r in card.get("requirements", []):
            high = r.get("max", False)
            for name in LIMITS:
                if name in r:
                    slack = bonus * LIMITS[name][2]
                    value = getattr(self, name)
                    if (value > r[name] + slack) if high else (value < r[name] - slack):
                        return False
            if "tag" in r:
                deficit += max(0, r.get("count", 1) - p.tags(r["tag"]))
            if "production" in r and p.prod[r["production"]] < r.get("count", 1):
                return False
            if "greeneries" in r and self.greeneries(p.index) < r["greeneries"]:
                return False
            if "cities" in r:
                have = self.cities() if r.get("all") else self.cities(p.index)
                if have < r["cities"]:
                    return False
        return deficit <= p.tags("wild")

    def can_play(self, p, card, free_cost=False):
        import special
        if not self.requirement_ok(p, card):
            return False
        if not free_cost:
            tags = card.get("tags", [])
            reserve = 5 if card["name"] == "Local Heat Trapping" else 0
            if self.payment(p, self.cost(p, card), "building" in tags, "space" in tags, reserve) is None:
                return False
        if card["type"] == "prelude" and card.get("startingMegaCredits", 0) < 0:
            gain = card.get("behavior", {}).get("stock", {}).get("megacredits", 0)
            if self.money(p) + gain < -card["startingMegaCredits"]:
                return False
        if not self.can_behavior(p, card, card.get("behavior", {})):
            return False
        check = special.CAN_PLAY.get(card["name"])
        return check is None or check(self, p, card)

    def put_in_play(self, p, card):
        """Met une carte en jeu : effets, puis réactions des cartes déjà là."""
        import special
        p.played.append(card)
        self.apply_behavior(p, card, card.get("behavior", {}))
        if card["name"] in special.PLAY:
            self.later(special.PLAY[card["name"]], self, p, card)
        self.later(special.on_card_played, self, p, card)

    def play_card(self, p, index, wanted=None):
        card = p.hand[index]
        tags = card.get("tags", [])
        reserve = 5 if card["name"] == "Local Heat Trapping" else 0
        pay = self.payment(p, self.cost(p, card), "building" in tags, "space" in tags, reserve, wanted)
        if pay is None or not self.can_play(p, card):
            raise ValueError("Carte injouable ou paiement insuffisant")
        self.note(f"{p.name} joue {card['name']}", p, "play", card["name"])
        self.spend(p, pay)
        p.hand.pop(index)
        p.next_discount = p.next_bonus = 0
        self.put_in_play(p, card)

    def play_prelude(self, p, card):
        if not self.can_play(p, card, free_cost=True):
            self.note(f"{p.name} ne peut pas jouer {card['name']} : +15 M€", p, "prelude", card["name"])
            p.res["megacredits"] += 15
            return
        self.note(f"{p.name} joue le prélude {card['name']}", p, "prelude", card["name"])
        self.put_in_play(p, card)
        owed = -card.get("startingMegaCredits", 0)
        if owed > 0:
            self.later(self.pay, p, owed)

    # ------------------------------------------------------------ actions de cartes
    def can_action(self, p, card):
        import special
        name = card["name"]
        if name in special.ACTIONS:
            return special.ACTIONS[name][0](self, p, card)
        return self.can_action_data(p, card, card["action"])

    def can_action_data(self, p, card, a):
        if "or" in a:
            return any(self.can_action_data(p, card, x) for x in a["or"]["behaviors"])
        spend = a.get("spend", {})
        for res, n in spend.items():
            if res == "resourcesHere" and p.card_resources(card) < n:
                return False
            if res == "megacredits" and self.payment(
                    p, n, spend.get("canUseSteel", False), spend.get("canUseTitanium", False)) is None:
                return False
            if res in RES and res != "megacredits" and p.res[res] < n:
                return False
        if "production" in a and not self.can_behavior(p, card, a):
            return False
        if "ocean" in a and self.oceans >= 9:
            return False
        g = a.get("global", {})
        if g and not a.get("stock") and all(getattr(self, k) >= LIMITS[k][1] for k in g):
            return False
        r = a.get("removeResourcesFromAnyCard")
        if r and not self.solo and not self.removable(p, r["type"]):
            return False
        add = a.get("addResourcesToAnyCard")
        if add and not self.holders(p, add.get("type")):
            return False
        if "drawCard" in a and isinstance(a["drawCard"], dict) and a["drawCard"].get("pay") \
                and not (self.deck or self.discard):
            return False
        return True

    def do_action(self, p, card, a):
        if "or" in a:
            options = [(describe_behavior(x), lambda x=x: self.do_action(p, card, x))
                       for x in a["or"]["behaviors"] if self.can_action_data(p, card, x)]
            self.choose(p, f"{card['name']} : choisissez", options)
            return
        spend = a.get("spend", {})
        for res, n in spend.items():
            if res == "resourcesHere":
                self.add_resource(p, card["name"], -n)
            elif res == "megacredits":
                self.pay(p, n, steel=spend.get("canUseSteel", False),
                         titanium=spend.get("canUseTitanium", False))
            elif res in RES:
                p.res[res] -= n
        effects = {k: v for k, v in a.items() if k not in ("spend", "removeResourcesFromAnyCard")}
        r = a.get("removeResourcesFromAnyCard")
        if r:
            options = [(f"{c['name']} ({q.name})", lambda q=q, c=c: (
                self.add_resource(q, c["name"], -1), self.apply_behavior(p, card, effects)))
                for q, c in self.removable(p, r["type"])]
            if self.solo:
                options.append(("Adversaire neutre", lambda: self.apply_behavior(p, card, effects)))
            self.choose(p, "Retirer une ressource de quelle carte ?", options)
            return
        self.apply_behavior(p, card, effects)

    def use_card(self, p, name):
        import special
        card = next(c for c in p.played if c["name"] == name)
        p.used.add(name)
        self.note(f"{p.name} utilise {name}", p, "action", name)
        if name in special.ACTIONS:
            special.ACTIONS[name][1](self, p, card)
        else:
            self.do_action(p, card, card["action"])

    # ------------------------------------------------------- projets standards
    def standard_cost(self, p, key):
        return STANDARDS[key][1] - (3 if key == "power" and p.has("ThorGate") else 0)

    def can_standard(self, p, key):
        if key == "sell":
            return bool(p.hand)
        if self.money(p) < self.standard_cost(p, key):
            return False
        if key == "asteroid":
            return self.temperature < 8
        if key == "aquifer":
            return self.oceans < 9
        if key == "city":
            return bool(self.spaces_for(p, "city"))
        if key == "greenery":
            return bool(self.spaces_for(p, "greenery"))
        return True

    def standard(self, p, key):
        import special
        if key == "sell":
            def sell(sel):
                self.note(f"{p.name} vend {len(sel)} brevet(s)", p, "sell")
                for o in sel:
                    p.hand.remove(o["card"])
                    self.discard.append(o["card"])
                p.res["megacredits"] += len(sel)
            self.ask(p, "Vendez des cartes (1 M€ chacune)", [{"card": c} for c in p.hand],
                     sell, 1, len(p.hand), kind="cards")
            return
        self.note(f"{p.name} : projet standard {STANDARDS[key][0]}", p, "standard")
        self.pay(p, self.standard_cost(p, key))
        special.on_standard(self, p, key)
        if key == "power":
            p.prod["energy"] += 1
        elif key == "asteroid":
            self.raise_global(p, "temperature", 1)
        elif key == "aquifer":
            self.later(self.place_ocean, p)
        elif key == "greenery":
            self.later(self.place_greenery, p)
        elif key == "city":
            p.prod["megacredits"] += 1
            self.later(self.place_city, p)

    # ------------------------------------------------------- jalons, récompenses
    def measure(self, p, counter):
        kind, _, arg = counter.partition(":")
        if kind == "tag":
            return p.tags(arg, wild=self.stage == "actions" and p.index == self.active)
        if kind == "production":
            return p.prod[arg]
        if kind == "resource":
            return sum(p.res[r] for r in arg.split("+"))
        if kind == "cities":
            return self.cities(p.index)
        if kind == "greeneries":
            return self.greeneries(p.index)
        if kind == "tiles":
            return sum(c["owner"] == p.index and c["tile"] != "ocean" for c in self.cells.values())
        if kind == "tr":
            return p.tr
        wild = self.stage == "actions" and p.index == self.active
        in_play = [c for c in p.played if c["type"] != "event"]
        mine = [c for c in self.cells.values() if c["owner"] == p.index and c["tile"] not in (None, "ocean")]
        if kind == "distinct_tags":
            found = {t for c in in_play for t in c.get("tags", [])}
            return len(found - {"wild"}) + (p.tags("wild") if wild else 0)
        if kind == "bio_tags":
            return sum(p.tags(t) for t in ("plant", "microbe", "animal")) + (p.tags("wild") if wild else 0)
        if kind == "with_requirements":
            return sum(bool(c.get("requirements")) for c in in_play if c["type"] in ("automated", "active"))
        if kind == "bottom_tiles":
            return sum(c["row"] >= 7 for c in mine)
        if kind == "south_tiles":
            return sum(c["row"] >= 5 for c in mine)
        if kind == "shore_tiles":
            return sum(any(n["tile"] == "ocean" for n in self.neighbours(c)) for c in mine)
        if kind == "all_productions":
            return sum(p.prod[r] > 0 for r in RES)
        if kind == "best_production":
            return max(p.prod.values())
        if kind == "project_cards":
            return sum(c["type"] in ("automated", "active") for c in p.played)
        if kind == "green_cards":
            return sum(c["type"] == "automated" for c in p.played)
        if kind == "expensive_cards":
            return sum(c["type"] in ("automated", "active") and c.get("cost", 0) >= 20 for c in p.played)
        if kind == "events":
            return p.events()
        if kind == "card_resources":
            return sum(p.card_resources(c) for c in p.played if c.get("resourceType"))
        if kind == "hand":
            return len(p.hand)
        raise ValueError(f"Compteur inconnu : {counter}")

    def can_claim(self, p, i):
        m = self.milestones[i]
        return (not self.solo and i not in self.claimed and len(self.claimed) < 3
                and self.money(p) >= 8 and self.measure(p, m["counter"]) >= m["min"])

    def can_fund(self, p, i):
        return (not self.solo and i not in self.funded and len(self.funded) < 3
                and self.money(p) >= AWARD_COSTS[len(self.funded)])

    def claim(self, p, i):
        self.note(f"{p.name} revendique le jalon {self.milestones[i]['name']}", p, "milestone")
        self.pay(p, 8)
        self.claimed[i] = p.index

    def fund_award(self, p, i, free=False):
        self.note(f"{p.name} finance la récompense {self.awards[i]['name']}", p, "award")
        if not free:
            self.pay(p, AWARD_COSTS[len(self.funded)])
        self.funded[i] = p.index

    # --------------------------------------------------------------- tour de jeu
    def turn_actions(self):
        """Actions possibles du joueur actif quand aucune décision n'est en attente."""
        if self.over or self.queue or self.stage != "actions":
            return []
        p = self.players[self.active]
        acts = [{"type": "play", "index": i} for i, c in enumerate(p.hand) if self.can_play(p, c)]
        acts += [{"type": "standard", "key": k} for k in STANDARDS if self.can_standard(p, k)]
        if p.res["plants"] >= self.plant_cost(p) and self.spaces_for(p, "greenery"):
            acts.append({"type": "plants"})
        if p.res["heat"] >= 8 and self.temperature < 8:
            acts.append({"type": "heat"})
        acts += [{"type": "card", "name": c["name"]} for c in p.played
                 if ("action" in c or c["name"] in special_actions())
                 and c["name"] not in p.used and self.can_action(p, c)]
        acts += [{"type": "milestone", "index": i} for i in range(5) if self.can_claim(p, i)]
        acts += [{"type": "award", "index": i} for i in range(5) if self.can_fund(p, i)]
        if p.actions_done and not self.solo:
            acts.append({"type": "end"})
        acts.append({"type": "pass"})
        return acts

    def plant_cost(self, p):
        return 8 - sum(c.get("behavior", {}).get("greeneryDiscount", 0) for c in p.played)

    def act(self, action):
        wanted = action.get("payment")
        base = {k: v for k, v in action.items() if k != "payment"}
        if base not in self.turn_actions():
            raise ValueError("Action impossible")
        p, kind = self.players[self.active], action["type"]
        if kind == "pass":
            p.passed = True
            self.note(f"{p.name} passe", p, "pass")
            self.next_turn()
        elif kind == "end":
            self.next_turn()
        else:
            def do():
                if kind == "play":
                    self.play_card(p, action["index"], wanted)
                elif kind == "standard":
                    self.standard(p, action["key"])
                elif kind == "plants":
                    self.note(f"{p.name} convertit ses plantes en forêt", p, "greenery")
                    p.res["plants"] -= self.plant_cost(p)
                    self.later(self.place_greenery, p)
                elif kind == "heat":
                    self.note(f"{p.name} augmente la température avec sa chaleur", p, "heat")
                    p.res["heat"] -= 8
                    self.raise_global(p, "temperature", 1)
                elif kind == "card":
                    self.use_card(p, action["name"])
                elif kind == "milestone":
                    self.claim(p, action["index"])
                elif kind == "award":
                    self.fund_award(p, action["index"])
            self._collect(do)
            p.actions_done += 1
        self.run()

    def next_turn(self):
        p = self.players[self.active]
        p.actions_done = 0
        n = len(self.players)  # le prochain dans le sens de la table
        others = [q for q in (self.players[(p.index + k) % n] for k in range(1, n)) if not q.passed]
        if others:
            self.active = others[0].index
        elif p.passed:
            self.stage = "production"

    def advance(self):
        """File vide : enchaîne les phases. False = un joueur doit choisir son action."""
        if self.stage in ("setup", "research"):
            if self.stage == "setup":
                self.record("Départ")
            self.stage, self.active = "actions", self.first
            self.start_turn()
        elif self.stage == "actions":
            p = self.players[self.active]
            if p.first_actions:
                self.start_turn()
            elif p.actions_done >= 2 and not self.solo:
                self.next_turn()
                if self.stage == "actions":
                    self.start_turn()
            else:
                return False
        elif self.stage == "production":
            self.production()
        else:
            self.finish()
        return True

    def start_turn(self):
        """Actions imposées par la corporation au premier tour."""
        p = self.players[self.active]
        if p.first_actions:
            self._collect(p.first_actions.pop(0))
            p.actions_done += 1

    def production(self):
        end = (self.generation >= self.last_generation) if self.solo else self.terraformed()
        self.record(str(self.generation))
        self.note("Derniers revenus" if end else f"— Génération {self.generation + 1} : revenus —", kind="income")
        for p in self.players:
            p.res["heat"] += p.res["energy"]
            p.res["energy"] = 0
            p.res["megacredits"] = max(0, p.res["megacredits"] + p.prod["megacredits"] + p.tr)
            for r in RES[1:]:
                p.res[r] += p.prod[r]
            p.passed, p.actions_done, p.tr_raised = False, 0, False
            p.used = set()
        if end:
            self.stage = "final_greenery"
            for i in range(len(self.players)):
                self.later(self.final_greenery, self.players[(self.first + i) % len(self.players)])
            return
        self.generation += 1
        self.first = (self.first + 1) % len(self.players)
        self.stage = "research"
        order = [self.players[(self.first + i) % len(self.players)] for i in range(len(self.players))]

        def buy(hands=None):
            for p in order:
                if self.parallel:
                    self.research(p, hands[p.index] if hands else None)
                else:
                    self.later(self.research, p, hands[p.index] if hands else None)
        if self.draft:
            self.later(self.draft_cards, [self.draw(4) for _ in self.players],
                       [[] for _ in self.players], buy,
                       None, 1 if self.generation % 2 == 0 else -1)
        else:
            buy()

    def research(self, p, cards=None):
        if cards is None:
            cards = self.draw(4)

        def then(sel):
            self.note(f"{p.name} achète {len(sel)} carte(s)", p, "buy")
            for o in sel:
                self.pay(p, 3)
                p.hand.append(o["card"])
            self.discard += [c for c in cards if all(o["card"] is not c for o in sel)]
        self.ask(p, f"{p.name} : achetez des cartes (3 M€ chacune)", [{"card": c} for c in cards],
                 then, 0, min(4, self.money(p) // 3), kind="cards", parallel=self.parallel)

    def final_greenery(self, p):
        if p.res["plants"] < self.plant_cost(p) or not self.spaces_for(p, "greenery"):
            return

        def yes():
            p.res["plants"] -= self.plant_cost(p)
            self.later(self.place_greenery, p)
            self.later(self.final_greenery, p)
        self.choose(p, "Dernière conversion : poser une forêt avec vos plantes ?",
                    [("Poser une forêt", yes), ("Terminer", lambda: None)], auto=False)

    def record(self, label):
        """Relevé des points et des productions de chacun, pour les courbes de fin de partie."""
        self.stats.append({"label": label, "players": [{"score": self.score(p), "prod": dict(p.prod)}
                                                       for p in self.players]})

    def finish(self):
        self.over = True
        self.record("Fin")
        self.note("Fin de la partie", kind="end")

    # -------------------------------------------------------------------- score
    def card_points(self, p, card):
        v = card.get("victoryPoints")
        if v is None:
            return 0
        if isinstance(v, (int, float)):
            return v
        here = p.card_resources(card)
        if v == "special":  # Search For Life
            return 3 if here else 0
        if "resourcesHere" in v:
            return here // v.get("per", 1) * v.get("each", 1)
        if "tag" in v:
            return p.tags(v["tag"])
        if "nextToThis" in v:
            cell = next((c for c in self.cells.values() if c.get("card") == card["name"]), None)
            if cell is None:
                return 0
            wanted = ("ocean",) if "oceans" in v else ("city", "capital")
            return sum(n["tile"] in wanted for n in self.neighbours(cell))
        if "cities" in v:
            return self.cities() // v.get("per", 1)
        return 0

    def score(self, p):
        parts = {"NT": p.tr, "Jalons": 5 * sum(w == p.index for w in self.claimed.values()),
                 "Récompenses": 0,
                 "Forêts": self.greeneries(p.index), "Villes": 0,
                 "Cartes": sum(self.card_points(p, c) for c in p.played)}
        for c in self.cells.values():
            if c["owner"] == p.index and c["tile"] in ("city", "capital"):
                parts["Villes"] += sum(n["tile"] == "greenery" for n in self.neighbours(c))
        for i in self.funded:
            values = [self.measure(q, self.awards[i]["counter"]) for q in self.players]
            best = max(values)
            if values[p.index] == best:
                parts["Récompenses"] += 5
            elif len(values) > 2 and values.count(best) == 1 \
                    and values[p.index] == sorted(values)[-2]:
                parts["Récompenses"] += 2
        parts["total"] = sum(parts.values())
        return parts


def special_actions():
    import special
    return special.ACTIONS


def describe_behavior(b):
    from texts import behavior_text
    return behavior_text(b)

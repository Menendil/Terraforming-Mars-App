"""Moteur de jeu (base + ère corporative + Prélude), solo ou 2 à 5 joueurs.

Règles portées en Python d'après https://github.com/terraforming-mars/terraforming-mars (GPL-3.0).

Le moteur avance par « décisions » : game.pending() renvoie la décision attendue
(qui, quoi, quelles options) et game.answer([indices]) y répond. Un bot ou une
interface n'ont besoin que de ces deux méthodes.
"""
import json
import random
from collections import deque
from copy import deepcopy
from pathlib import Path

DATA = Path(__file__).parent / "data"
RES = ["megacredits", "steel", "titanium", "plants", "energy", "heat"]
FR = {"megacredits": "M€", "steel": "acier", "titanium": "titane",
      "plants": "plantes", "energy": "énergie", "heat": "chaleur"}
LIMITS = {"temperature": (-30, 8, 2), "oxygen": (0, 14, 1), "oceans": (0, 9, 1), "venus": (0, 30, 2)}
# Bonus imprimés sur les pistes : {valeur atteinte: bonus}.
TRACKS = {"temperature": {-24: "heat", -20: "heat", 0: "ocean"}, "oxygen": {8: "temperature"}, "oceans": {},
          "venus": {8: "card", 16: "tr"}}
# Amazonis Planitia, plus grand : pistes plus longues et autres bonus. Au-delà de 30 %, Vénus avance de 1 %.
BIG_MAP = "Amazonis Planitia"
BIG_LIMITS = {"temperature": (-30, 14, 2), "oxygen": (0, 18, 1), "oceans": (0, 11, 1), "venus": (0, 33, 2)}
BIG_TRACKS = {"temperature": {-24: "heat", -20: "heat", -12: "plants", 0: "ocean"}, "oxygen": {7: "card", 11: "temperature"},
              "oceans": {}, "venus": {8: "card", 16: "colony", 22: "tr"}}
FIRST_MAPS = ("Tharsis", "Hellas", "Elysium")  # les seules avant la 1.15
CELL_PRICE = {"ocean": 6, "temperature": 4, "colony": 5}  # bonus de case payants
STANDARDS = {"sell": ("Vendre des brevets", 0), "power": ("Centrale électrique", 11),
             "asteroid": ("Astéroïde", 14), "aquifer": ("Aquifère", 18),
             "greenery": ("Forêt", 23), "city": ("Ville", 25),
             "venus": ("Extraction atmosphérique (Vénus)", 15), "colony": ("Colonie", 17)}
MECHANICS = ("venus", "colonies", "turmoil")  # extensions qui ajoutent des règles ; les autres n'ajoutent que des cartes
AWARD_COSTS = (8, 14, 20)


HOVERLORD = {"name": "Seigneur des airs", "desc": "7 flotteurs sur vos cartes", "counter": "floaters", "min": 7, "map": "Vénus"}
VENUPHILE = {"name": "Vénuphile", "desc": "Le plus de badges Vénus", "counter": "tag:venus", "map": "Vénus"}


def _colony(build, trade, owner, text, **more):
    return dict(build=build, trade=trade, owner=owner, buildText=text, **more)


# build : à l'installation ; trade : selon le curseur (0 à 6) ; owner : pour chaque colonie quand on y commerce.
COLONIES = {
    "Callisto": _colony(("prod:energy", 1), ("energy", [0, 2, 3, 5, 7, 10, 13]), ("energy", 3), "production d'énergie +1"),
    "Cérès": _colony(("prod:steel", 1), ("steel", [1, 2, 3, 4, 6, 8, 10]), ("steel", 2), "production d'acier +1"),
    "Encelade": _colony(("resource", 3), ("resource", [0, 1, 2, 3, 4, 4, 5]), ("resource", 1), "3 microbes sur une carte",
                        resource="Microbe"),
    "Europe": _colony(("ocean", 1), (["prod:megacredits"] * 2 + ["prod:energy"] * 2 + ["prod:plants"] * 3, [1] * 7),
                      ("megacredits", 1), "posez un océan"),
    "Ganymède": _colony(("prod:plants", 1), ("plants", [0, 1, 2, 3, 4, 5, 6]), ("plants", 1), "production de plantes +1"),
    "Io": _colony(("prod:heat", 1), ("heat", [2, 3, 4, 6, 8, 10, 13]), ("heat", 2), "production de chaleur +1"),
    "Lune": _colony(("prod:megacredits", 2), ("megacredits", [1, 2, 4, 7, 10, 13, 17]), ("megacredits", 2),
                    "production de M€ +2"),
    "Miranda": _colony(("resource", 1), ("resource", [0, 1, 1, 2, 2, 3, 3]), ("cards", 1), "1 animal sur une carte",
                       resource="Animal"),
    "Pluton": _colony(("cards", 2), ("cards", [0, 1, 2, 2, 3, 3, 4]), ("swap", 1), "piochez 2 cartes"),
    "Titan": _colony(("resource", 3), ("resource", [0, 1, 1, 2, 3, 3, 4]), ("resource", 1), "3 flotteurs sur une carte",
                     resource="Floater"),
    "Triton": _colony(("titanium", 3), ("titanium", [0, 1, 1, 2, 3, 4, 5]), ("titanium", 1), "gagnez 3 titane"),
}


def load(name):
    with open(DATA / f"{name}.json", encoding="utf-8") as f:
        return json.load(f)


def extension_cards(ext, rules=7, prelude=True, solo=False):
    """Cartes projet des extensions choisies. ext : {extension: "cards" | "rules" | "both"}.
    cards : cartes jouables sans la mécanique de l'extension ; rules : la mécanique et les cartes qui s'en servent."""
    active = {m for m in MECHANICS if ext.get(m) in ("rules", "both")}
    out = []
    for c in load("extensions"):
        mode, needs = ext.get(c["set"], "off"), set(c.get("needs", []))
        if mode == "off" or not needs <= active:
            continue
        if c["set"] in MECHANICS and mode != "both" and (mode == "rules") != bool(needs):
            continue
        out.append(c)
    if rules == 1:  # parties commencées avant la 1.6 : même pioche
        useful = any(c.get("resourceType") == "Floater" for c in out)
        return [c for c in out if useful or not c.get("needsFloaters")]
    # Cartes injouables avec ces réglages. Les flotteurs demandent la mécanique de Vénus.
    # needsVenus : cartes à flotteurs des autres extensions ; la valeur dit depuis quelle version des règles.
    source = {"venus"} if rules > 5 else {"venus", "colonies"}
    return [c for c in out if not (c.get("needsVenus", 99) <= rules and "venus" not in active
                                   or c.get("needsFloaters") and not active & source
                                   or c.get("needsPrelude") and not prelude
                                   or c.get("needsRivals") and solo)]


def starters(kind, ext, rules, automa=None):
    """Corporations ou préludes de la boîte de base, puis ceux de Prélude 2."""
    out = load({"corporation": "corporations", "prelude": "preludes"}[kind])
    if rules < 9:  # parties commencées avant la 1.19 : Aquifer Turbines ne posait pas son océan
        for c in out:
            if c["name"] == "Aquifer Turbines":
                del c["behavior"]["ocean"]
    if rules > 2 and ext.get("prelude2") == "cards":  # le livret Automa retire Recession
        active = {m for m in MECHANICS if rules > 3 and ext.get(m) in ("rules", "both")}
        out += [c for c in load("prelude2") if c["type"] == kind and set(c.get("needs", [])) <= active
                and not (automa and c["name"] == "Recession")]
    return out


class Decision:
    def __init__(self, player, title, options, then, low=1, high=1, kind="choice", extra=None):
        self.player, self.title, self.options, self.then = player, title, options, then
        self.min, self.max, self.kind, self.extra = low, high, kind, extra or {}


class Production(dict):
    """Les productions d'un joueur. Suitable Infrastructure réagit à la première hausse de chaque action."""
    def __init__(self, player):
        super().__init__(dict.fromkeys(RES, 0))
        self.player = player

    def __setitem__(self, key, value):
        old, p = self[key], self.player
        super().__setitem__(key, value)
        if value > old and not p.boosted and p.has("Suitable Infrastructure") \
                and (p.game.stage == "setup" or p.game.stage == "actions" and p.game.active == p.index):
            p.boosted = True
            p.res["megacredits"] += 2

    def __deepcopy__(self, memo):  # copie d'une partie (ai.py), sans déclencher d'effet
        new = memo[id(self)] = Production.__new__(Production)
        dict.update(new, self)
        new.player = deepcopy(self.player, memo)
        return new

    def update(self, *args, **kw):
        for k, v in dict(*args, **kw).items():
            self[k] = v


class Player:
    bot = False  # vrai pour MarsBot (automa.py)

    def __init__(self, game, index, name):
        self.game, self.index, self.name = game, index, name
        self.res = dict.fromkeys(RES, 0)
        self.prod = Production(self)
        self.tr = 20
        self.hand, self.played = [], []  # played : corporation, préludes et cartes
        self.corp = None
        self.used = set()          # actions déjà utilisées cette génération
        self.resources = {}        # nom de carte -> microbes, animaux, etc.
        self.passed = False
        self.actions_done = 0
        self.tr_raised = False
        self.boosted = False       # Suitable Infrastructure : déjà servie pendant cette action
        self.tr_blocked = False    # Preservation Program : premier NT de la phase d'action déjà passé
        self.keep_energy = None    # énergie gardée à la production (Supercapacitors)
        self.next_discount = 0     # Indentured Workers, Eccentric Sponsor
        self.next_bonus = 0        # Special Design, Ecology Experts
        self.first_actions = []    # actions imposées au premier tour
        self.preview = []          # corporation et préludes choisis, pas encore en jeu : pour montrer les remises
        self.fleets, self.trades = 1, 0              # Colonies : flottes et commerces de la génération
        self.trade_offset = self.trade_discount = 0
        self.attackers = set()     # qui m'a attaqué cette génération (Law Suit)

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
                 map="Tharsis", goals="map", ext=None, rules=7, automa=None, test=()):
        """automa : niveau de MarsBot pour une partie à un joueur contre lui, ou None.
        test : places qui choisissent leur corporation et leurs préludes parmi toutes les cartes (mode test).
        rules : version des règles, pour rejouer les anciennes sauvegardes (1 : avant la 1.6 ; 2 : avant la 1.8 ; 3 : avant la 1.9 ; 4 : avant la 1.11 ; 5 : avant la 1.12 ; 6 : avant la 1.15 ; 8 : avant la 1.19)."""
        if not 1 <= len(players) <= 5:
            raise ValueError("De 1 à 5 joueurs")
        self.parallel = parallel  # un écran par joueur : les choix indépendants se font en même temps
        self.rng = random.Random(seed)
        self.players = [Player(self, i, n) for i, n in enumerate(players)]
        self.solo = len(self.players) == 1 and not automa
        self.humans = list(self.players)
        self.automa = None
        self.test = tuple(test)
        self.prelude = prelude
        self.draft = draft and len(self.players) > 1
        maps = {m["name"]: m for m in load("maps")}
        chance = random.Random(f"mise-en-place {seed}")  # à part : ne change pas la pioche
        if map == "random":
            map = chance.choice(sorted(m for m in maps if m in FIRST_MAPS or rules > 6 and not (automa and m == BIG_MAP)))
        if map not in maps:
            raise ValueError("Carte de Mars inconnue")
        if automa and map == BIG_MAP:
            raise ValueError("MarsBot ne sait pas jouer sur Amazonis Planitia")
        self.board = maps[map]
        self.limits, self.tracks = (BIG_LIMITS, BIG_TRACKS) if map == BIG_MAP else (LIMITS, TRACKS)
        mechanics = {m for m in MECHANICS if (ext or {}).get(m) in ("rules", "both")}
        useless = {b for b, m in (("colony", "colonies"), ("delegate", "turmoil")) if m not in mechanics}
        width = max(self.board["rows"])
        self.cells = {}
        for s in self.board["spaces"]:
            key = f"{s['row']},{s['col']}"
            self.cells[key] = dict(s, bonus=[b for b in s["bonus"] if b not in useless], id=key, x=2 * s["col"] + width - self.board["rows"][s["row"]],
                                   tile=None, owner=None, claimed=None)
        self.beside = None  # cases voisines de chaque case, calculées une fois
        self.colonies = []  # villes hors de Mars : {name, owner}
        objectives = load("objectifs")
        self.milestones, self.awards = (self.pick_goals(objectives, kind, goals, chance, rules, mechanics)
                                        for kind in ("milestones", "awards"))
        self.claimed, self.funded = {}, {}
        self.temperature, self.oxygen, self.oceans, self.venus = -30, 0, 0, 0
        ext = ext or {}
        if any(v not in ("off", "cards", "rules", "both") for v in ext.values()):
            raise ValueError("Réglage d'extension inconnu")
        if automa and any(ext.get(m) in ("rules", "both") for m in MECHANICS):
            raise ValueError("MarsBot ne connaît pas encore les règles de Vénus, de Colonies ni de Turmoil")
        self.rules = rules
        self.with_venus, self.with_colonies, with_turmoil = (ext.get(m) in ("rules", "both") for m in MECHANICS)
        self.government = False      # phase du gouvernement mondial : ni NT ni bonus
        self.vermin = False          # Vermin a atteint 10 animaux
        self.plants_removed = False  # un joueur a retiré les plantes d'un autre cette génération
        self.colony_tiles = []
        if self.with_venus:
            self.milestones = self.milestones + [HOVERLORD]
            self.awards = self.awards + [VENUPHILE]
        if self.with_colonies:
            count = len(self.players) + (3 if len(self.players) <= 2 else 2)
            names = sorted(COLONIES)
            if rules > 1:  # une tuile qu'aucune carte ne peut activer ne sert à rien
                kinds = {c.get("resourceType") for c in load("cartes") + extension_cards(ext, rules, prelude, self.solo)}
                names = [n for n in names if COLONIES[n].get("resource", None) in kinds | {None}]
            for name in sorted(chance.sample(names, count)):
                self.colony_tiles.append({"name": name, "active": "resource" not in COLONIES[name], "track": 1,
                                          "owners": [], "visitor": None})
        banned = set(banned)
        cards = [c for c in load("cartes") if c["name"] not in banned]
        if not prelude:
            cards = [c for c in cards if c["set"] != "prelude"]
        extra = [c for c in extension_cards(ext, rules, prelude, self.solo) if c["name"] not in banned]
        replaced = {c.get("replaces") for c in extra}
        cards = [c for c in cards if c["name"] not in replaced] + extra
        self.deck = self.rng.sample(cards, len(cards))
        self.discard = []
        corps = [c for c in starters("corporation", ext, rules, automa) if c["name"] not in banned]
        if not prelude:
            corps = [c for c in corps if c["set"] != "prelude"]
        self.corp_deck = self.rng.sample(corps, len(corps))
        preludes = [c for c in starters("prelude", ext, rules, automa) if c["name"] not in banned]
        n = len(self.players)
        for have, need, what in ((len(corps), 2 * n, "corporations"), (len(cards), 20 * n, "cartes"),
                                 (len(preludes), 4 * n if prelude else 0, "préludes")):
            if have < need:
                raise ValueError(f"Trop de cartes bannies : il faut au moins {need} {what}")
        if automa:
            self.automa = automa_module().Bot(self, 1, automa)
            self.players.append(self.automa)
        self.prelude_deck = self.rng.sample(preludes, len(preludes)) if prelude else []
        self.generation = 1
        self.last_generation = (12 if prelude else 14) if self.solo else None
        if self.solo and map == BIG_MAP:
            self.last_generation += 1
        if automa:  # au-delà, MarsBot gagne d'office
            self.last_generation = 17 if prelude else 19
        self.first = 0
        self.active = 0
        self.wanted = self.chosen = None  # paiement et option choisis pour l'action en cours
        self.over = self.lost = False  # lost : contre MarsBot, plus de générations
        self.stage = "setup"
        self.stats = []        # relevés pour les courbes de fin de partie : un au départ, puis un par génération
        self.log = []          # journal : une entrée par action, avec ce qu'elle a changé
        self.queue = deque()   # fonctions ou Decision à traiter, dans l'ordre
        self._due = 0          # M€ que coûte la carte en cours d'examen (politique des Rouges)
        self._front = None     # tâches ajoutées par la tâche en cours
        self.turmoil = turmoil().Turmoil(self, chance) if with_turmoil else None
        self._seen = self.snapshot()
        self.setup()

    def pick_goals(self, objectives, kind, goals, chance, rules, mechanics):
        """goals : "map" (ceux de la carte), "random", ou {milestones: [...], awards: [...]}."""
        every = [g for g in objectives[kind] if rules > 6 or g["map"] in FIRST_MAPS]
        useful = [g for g in every if g.get("needs") in mechanics | {None}]  # Pionnier demande Colonies, etc.
        if goals == "random":
            return chance.sample(useful, 5)
        if isinstance(goals, dict):
            chosen = [g for g in every if g["name"] in goals.get(kind, [])]
            if len(chosen) != 5:
                raise ValueError("Choisissez exactement 5 jalons et 5 récompenses")
            for g in chosen:
                if g not in useful:
                    raise ValueError(f"Le jalon {g['name']} demande une extension absente de cette partie")
            return chosen
        own = [g for g in every if g["map"] == self.board["name"]]
        # Un jalon hors d'atteinte sans son extension laisse sa place à un autre, tiré au hasard.
        for i, g in enumerate(own):
            if g not in useful:
                own[i] = chance.choice([x for x in useful if all(x["counter"] != y["counter"] for y in own)])
        return own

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
        """options : liste de (libellé, fonction), ou (libellé, fonction, carte, son propriétaire) pour la montrer."""
        if not options:
            return
        if auto and len(options) == 1:
            options[0][1]()
            return
        self.ask(player, title, [{"label": o[0], "run": o[1], "about": o[2:]} for o in options],
                 lambda chosen: chosen[0]["run"]())

    def snapshot(self):
        nothing = dict.fromkeys(RES, 0)  # MarsBot n'a que des M€ ; ses pistes ne sont pas des productions
        players = [{"res": dict(nothing, megacredits=p.money) if p.bot else dict(p.res),
                    "prod": nothing if p.bot else dict(p.prod), "tr": p.tr, "cards": len(p.hand)}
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
        offers = [None if p.index in self.test else
                  ([self.corp_deck.pop(), self.corp_deck.pop()],
                   [self.prelude_deck.pop() for _ in range(4)] if self.prelude else [])
                  for p in self.humans]
        if self.test:  # deux joueurs peuvent prendre la même carte : ils choisissent en même temps
            self.note("Mode test : corporation et préludes au choix")
            every = [sorted(pile, key=lambda c: c["name"]) for pile in (self.corp_deck, self.prelude_deck)]
            offers = [o or (list(every[0]), list(every[1])) for o in offers]
        if not self.draft:
            self.initial_choices(offers, [self.draw(10) for _ in self.humans])
            if self.automa:
                self.automa.deal()
        else:  # deux paquets de 5 cartes, draftés l'un après l'autre
            refs = [[] if p.index in self.test else corps + preludes for p, (corps, preludes) in zip(self.humans, offers)]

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
            way = "à gauche" if step == 1 else "à droite"
            to = self.players[(p.index + step) % len(self.players)].name
            self.ask(p, f"{p.name} : draft, gardez 1 carte (le reste passe {way}, à {to})",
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

        rows = list(zip(self.humans, offers, hands))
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

        p.preview = [corp] + chosen[p.index].get("preludes", [])

        def then(sel):
            chosen[p.index]["cards"] = [o["card"] for o in sel]
            self.discard += [c for c in cards if c not in chosen[p.index]["cards"]]
        budget = corp["startingMegaCredits"]
        self.ask(p, f"{p.name} : achetez vos cartes (3 M€ chacune, budget {budget} M€)",
                 [{"card": c} for c in cards], then, 0, min(10, budget // 3), kind="cards",
                 parallel=self.parallel)

    def start_corporations(self, chosen):
        if self.test:  # les cartes choisies ne sont plus à piocher
            taken = {c["name"] for x in chosen.values() for c in [x["corp"], *x.get("preludes", [])]}
            for pile in (self.corp_deck, self.prelude_deck):
                pile[:] = [c for c in pile if c["name"] not in taken]
        for p in self.humans:
            corp = chosen[p.index]["corp"]
            p.corp, p.preview = corp, []
            self.note(f"{p.name} joue {corp['name']}", p, "corp", corp["name"])
            p.res["megacredits"] = corp["startingMegaCredits"]
            p.hand += chosen[p.index]["cards"]
            p.res["megacredits"] -= 3 * len(chosen[p.index]["cards"])
            self.later(self.put_in_play, p, corp)
            self.later(self.corp_first_action, p, corp)
        if self.rules > 3:  # avant les préludes, dont certains installent une colonie
            self.solo_colonies()
        for p in self.humans:
            for card in chosen[p.index].get("preludes", []):
                self.later(self.play_prelude, p, card)
        if self.rules < 4:
            self.solo_colonies()

    def solo_colonies(self):
        if self.solo and self.with_colonies:  # solo : production M€ -2 et une tuile colonie en moins
            p = self.players[0]
            p.prod["megacredits"] -= 2

            def remove(t):
                self.colony_tiles.remove(t)
            self.later(self.choose, p, "Retirez une tuile colonie de la partie",
                       [(t["name"], lambda t=t: remove(t)) for t in self.colony_tiles], False)

    def corp_first_action(self, p, corp):
        if corp["name"] == "Spire":
            def spire():
                p.hand += self.draw(4)
                self.later(self.discard_cards, p, 3)
            p.first_actions.append(spire)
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

    def draw_matching(self, n, tag=None, test=None):
        test = test or (lambda c: tag in c["tags"])
        out, skipped = [], []
        while len(out) < n:
            got = self.draw(1)
            if not got:
                break
            (out if test(got[0]) else skipped).append(got[0])
        self.discard += skipped
        return out

    def draw_to_hand(self, p, spec):
        if isinstance(spec, int):
            p.hand += self.draw(spec)
            return
        count = self.count(p, spec.get("count", 1))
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
        if self.beside is None:
            at = {(c["row"], c["x"]): k for k, c in self.cells.items()}
            steps = ((0, -2), (0, 2), (-1, -1), (-1, 1), (1, -1), (1, 1))
            self.beside = {k: [at[c["row"] + dr, c["x"] + dx] for dr, dx in steps if (c["row"] + dr, c["x"] + dx) in at]
                           for k, c in self.cells.items()}
        return iter([self.cells[k] for k in self.beside[cell["id"]]])

    def spaces_for(self, p, where):
        """where : ocean, land, city, greenery, isolated, volcanic, ocean_greenery."""
        index = p.index if p else None

        def free(c):
            # Bonus payant (océan sur Hellas, température sur Vastitas, colonie sur Cimmeria) : il faut pouvoir payer.
            if p and not p.bot:
                for b in c["bonus"]:
                    if b in CELL_PRICE and (self.money(p) < CELL_PRICE[b] and self.sells(p, b)
                                            or b == "colony" and not self.sells(p, b)):
                        return False
            return (c["tile"] is None and not c.get("reserved") and not c.get("nomads")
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

    def sells(self, p, bonus):
        """Un bonus de case payant sert-il encore à quelque chose ?"""
        if bonus == "colony":
            return bool(self.open_colonies(p))
        return self.steps_left("oceans" if bonus == "ocean" else bonus) > 0

    def place(self, p, tile, spaces, title, after=None, chooser=None):
        """Demande au joueur (ou à chooser) une case parmi spaces, puis pose la tuile de p."""
        def then(sel):
            cell = self.cells[sel[0]["space"]]
            self.put_tile(p, cell, tile)
            if after:
                after(cell)
        spaces = list(spaces)
        if chooser and chooser is not p:
            title += f" pour {p.name}"
        self.ask(chooser or p, title, [{"space": c["id"]} for c in spaces], then, kind="space")

    def place_ocean(self, p, where="ocean", after=None, first_player=False):
        if not self.steps_left("oceans"):
            return
        if p.bot:
            p.tile("ocean")
            return
        self.place(p, "ocean", self.spaces_for(p, where), "Posez un océan", after,
                   self.players[self.first] if first_player else None)

    def place_city(self, p, spaces=None, title="Posez une ville"):
        self.place(p, "city", self.spaces_for(p, "city") if spaces is None else spaces, title)

    def place_greenery(self, p, where="greenery"):
        spaces = self.spaces_for(p, where) or self.spaces_for(p, "greenery")
        self.place(p, "greenery", spaces, "Posez une forêt")

    def put_tile(self, p, cell, tile):
        if self.government:
            self.note("Le gouvernement mondial pose un océan", None, tile)
            cell.update(tile=tile, owner=None, claimed=None)
            self.on_tile(p, cell, tile)
            self.raise_global(p, "oceans", 1)
            return
        labels = {"ocean": "un océan", "city": "une ville", "greenery": "une forêt"}
        self.note(f"{p.name} pose {labels.get(tile, 'une tuile spéciale')}", p, tile)
        covered = cell["tile"] is not None  # Kaguya Tech : le bonus de la case a déjà été pris
        cell["tile"] = tile
        cell["owner"] = None if tile == "ocean" else p.index
        cell["claimed"] = None
        self.cell_bonus(p, cell, covered)
        if self.turmoil and self.stage == "actions":
            if self.turmoil.ruling == "Mars First":
                p.res["steel"] += 1
            if self.turmoil.ruling == "Greens" and tile == "greenery":
                p.res["megacredits"] += 4
        self.on_tile(p, cell, tile)
        if tile == "ocean":
            self.raise_global(p, "oceans", 1)
        if tile == "greenery":
            self.raise_global(p, "oxygen", 1)

    def cell_bonus(self, p, cell, covered=False, seaside=True):
        if p.bot:
            p.cell_bonus(cell)
            return
        for b in [] if covered else cell["bonus"]:
            if self.stage == "final_greenery":
                p.res["plants"] += b == "plants"
            elif b == "card":
                p.hand += self.draw(1)
            elif b in CELL_PRICE:
                if self.sells(p, b) and self.money(p) >= CELL_PRICE[b]:
                    self.pay(p, CELL_PRICE[b])
                    if b == "ocean":
                        self.later(self.place_ocean, p)
                    elif b == "colony":
                        self.later(self.build_colony, p)
                    else:
                        self.raise_global(p, b, 1)
            elif b == "any":
                self.choose(p, "Bonus de la case : quelle ressource gagner ?",
                            [(FR[r][0].upper() + FR[r][1:], lambda r=r: p.res.update({r: p.res[r] + 1})) for r in RES])
            elif b != "delegate":
                p.res[b] += 1
        if not covered and "delegate" in cell["bonus"] and self.stage != "final_greenery":
            self.turmoil.send_many(p, cell["bonus"].count("delegate"))
        if seaside:
            p.res["megacredits"] += 2 * sum(n["tile"] == "ocean" for n in self.neighbours(cell))

    def on_tile(self, active, cell, tile):
        if active and cell is not None and active.has("Mining Guild") \
                and {"steel", "titanium"} & set(cell["bonus"]):
            active.prod["steel"] += 1
        extensions().on_tile(self, active, cell, tile)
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
    def reds(self):
        """Rouges au pouvoir : chaque NT gagné pendant la phase d'action coûte 3 M€."""
        return self.turmoil is not None and self.turmoil.ruling == "Reds" and self.stage == "actions"

    def can_afford_tr(self, p, steps, spent=0):
        return not self.reds() or self.money(p) - spent >= 3 * steps

    def tr_steps(self, p, card, b):
        """NT que ces effets vont rapporter, seuils compris."""
        n = b.get("tr", 0)
        up = dict.fromkeys(LIMITS, 0)
        up.update(b.get("global", {}))
        if "ocean" in b:
            up["oceans"] += b["ocean"].get("count", 1)
        if "greenery" in b:
            up["oxygen"] += 1
        named = {"Terraforming Ganymede": 1 + p.tags("jovian") + card.get("tags", []).count("jovian"), "Flooding": 1,
                 "Atmoscoop": 2}
        if card["name"] in named and b is card.get("behavior", b):
            n += named[card["name"]]
        left = {k: self.steps_left(k) for k in LIMITS}

        def crossed(name, bonus):
            now, size = getattr(self, name), LIMITS[name][2]
            return any(b == bonus and now < v <= now + size * up[name] for v, b in self.tracks[name].items())
        if min(up["oxygen"], left["oxygen"]) and crossed("oxygen", "temperature"):
            up["temperature"] += 1
        if min(up["temperature"], left["temperature"]) and crossed("temperature", "ocean"):
            up["oceans"] += 1
        n += crossed("venus", "tr")
        return n + sum(min(up[k], left[k]) for k in LIMITS)

    def raise_tr(self, p, n):
        if n > 0 and self.stage == "actions":
            if not p.tr_blocked and p.has("Preservation Program"):
                self.note("Preservation Program : premier NT de la génération perdu", p, "info", "Preservation Program")
                n -= 1
            p.tr_blocked = True
        if n > 0:
            if self.reds():  # déjà vérifié avant l'action, sauf NT imprévu (bonus de case...) : on paie ce qu'on peut
                self.pay(p, min(3 * n, self.money(p)))
            p.tr += n
            p.tr_raised = True
            if p.has("Terraforming Deal"):
                p.res["megacredits"] += 2 * n

    def steps_left(self, name):
        """Crans qui restent avant le maximum du plateau."""
        value, (_, high, size) = getattr(self, name), self.limits[name]
        if name == "venus" and high > 30:  # de 1 en 1 au-delà de 30 %
            return max(0, 30 - value) // size + high - max(value, 30)
        return max(0, (high - value) // size)

    def raise_global(self, p, name, steps):
        for _ in range(steps):
            value = getattr(self, name)
            if not self.steps_left(name):
                return
            value += 1 if name == "venus" and value >= 30 else self.limits[name][2]
            bonus = self.tracks[name].get(value)
            setattr(self, name, value)
            if self.stage == "final_greenery":
                continue
            if not self.government:
                if name == "venus" and p.has("Venus Contract"):
                    p.res["megacredits"] += 3
                self.raise_tr(p, 1)
                if bonus == "card":
                    p.hand += self.draw(1)
                if bonus == "tr":
                    self.raise_tr(p, 1)
                if bonus == "plants":
                    p.prod["plants"] += 1
                if bonus == "colony" and self.with_colonies:
                    self.later(self.build_colony, p)
                if name == "temperature" and p.has("Homeostasis Bureau"):
                    p.res["megacredits"] += 3
            if name == "temperature":
                if bonus == "heat" and not self.government:
                    if p.bot:
                        p.gain(2)
                    else:
                        p.prod["heat"] += 1
                if bonus == "ocean":
                    if p.bot:
                        p.tile("ocean") or p.fail()
                    else:
                        self.later(self.place_ocean, p)
            if bonus == "temperature":
                if p.bot and self.temperature >= 8:
                    p.fail()
                self.raise_global(p, "temperature", 1)

    def terraformed(self):
        # En solo, Vénus doit aussi être terraformée ; à plusieurs, elle ne retarde pas la fin.
        return not any(self.steps_left(k) for k in ("temperature", "oxygen", "oceans")
                       + (("venus",) if self.solo and self.with_venus else ()))

    # ------------------------------------------------------------- paiement
    def money(self, p):
        return p.res["megacredits"] + (p.res["heat"] if p.has("Helion") else 0)

    def values(self, p):
        steel = 2 + sum(c.get("behavior", {}).get("steelValue", 0) for c in p.played)
        titanium = 3 + sum(c.get("behavior", {}).get("titaniumValue", 0) for c in p.played)
        if self.turmoil and self.turmoil.ruling == "Unity":
            titanium += 1
        return {"steel": steel, "titanium": titanium}

    def cost(self, p, card, once=True):
        """once=False : sans la remise à usage unique, qui ne vaut que pour la prochaine carte jouée."""
        total = card.get("cost", 0) - (p.next_discount if once else 0)
        for c in p.played or p.preview:
            if c["name"] == "Cutting Edge Technology" and card.get("requirements"):
                total -= 2
            for d in discounts(c):
                tag = d.get("tag")
                if d.get("per") == "card" or not tag:
                    if not tag or tag in card["tags"]:
                        total -= d["amount"]
                else:
                    total -= d["amount"] * card["tags"].count(tag)
        return max(0, total)

    def substitutes(self, p, card):
        """Autres moyens de payer cette carte : {clé: (valeur, disponible)}. Clé : ressource ou nom de carte."""
        out, tags = {}, card.get("tags", [])
        if "venus" in tags and p.has("Dirigibles"):
            n = p.resources.get("Dirigibles", 0)
            if card["name"] == "Stratospheric Birds" and self.floaters(p) == n:
                n -= 1  # il faut garder un flotteur à dépenser
            out["Dirigibles"] = (3, max(0, n))
        if {"space", "city"} & set(tags) and p.has("Carbon Nanosystems"):
            out["Carbon Nanosystems"] = (4, p.resources.get("Carbon Nanosystems", 0))
        if "building" in tags and p.has("Martian Lumber Corp"):
            lost = -min(0, self.count(p, card.get("behavior", {}).get("stock", {}).get("plants", 0)))
            lost += {"Potatoes": 2, "Shipment to Earth": 3}.get(card["name"], 0)
            out["plants"] = (3, max(0, p.res["plants"] - lost))
        return {k: v for k, v in out.items() if v[1] > 0}

    def card_payment(self, p, card, wanted=None):
        tags = card.get("tags", [])
        reserve = 5 if card["name"] == "Local Heat Trapping" else 0
        return self.payment(p, self.cost(p, card), "building" in tags, "space" in tags, reserve, wanted,
                            self.substitutes(p, card))

    def payment(self, p, cost, steel=False, titanium=False, reserve_heat=0, wanted=None, extras=None):
        """Renvoie {ressource: quantité} ou None. wanted fixe tout sauf les M€."""
        extras = extras or {}
        values, pay, left = self.values(p), {}, cost
        heat = max(0, p.res["heat"] - reserve_heat) if p.has("Helion") else 0
        if wanted is not None:
            for res, ok in (("steel", steel), ("titanium", titanium), ("heat", p.has("Helion"))):
                n = int(wanted.get(res, 0))
                if n < 0 or (n and not ok) or n > (heat if res == "heat" else p.res[res]):
                    return None
                pay[res] = n
                left -= n * values.get(res, 1)
            for key, (value, available) in extras.items():
                n = int(wanted.get(key, 0))
                if not 0 <= n <= available:
                    return None
                pay[key] = n
                left -= n * value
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
            for key, (value, available) in extras.items():
                while left > p.res["megacredits"] and pay.get(key, 0) < available:
                    pay[key] = pay.get(key, 0) + 1
                    left = max(0, left - value)
            if left > p.res["megacredits"]:
                pay["heat"] = min(heat, left - p.res["megacredits"])
                left -= pay["heat"]
        if left > p.res["megacredits"]:
            return None
        pay["megacredits"] = left
        return pay

    def spend(self, p, pay):
        for r, n in pay.items():
            if r in p.res:
                p.res[r] -= n
            elif n:
                self.add_resource(p, r, -n)

    def pay(self, p, amount, **kw):
        wanted, self.wanted = self.wanted, None  # paiement choisi par le joueur pour son action
        payment = self.payment(p, amount, wanted=wanted, **kw)
        if payment is None:
            raise ValueError("Pas assez de ressources")
        self.spend(p, payment)

    # ------------------------------------------------------------ comptages
    def count(self, p, spec):
        """Valeur d'un montant : nombre fixe ou {tag|cities|colonies|floaters|eventsPlayed, per, each, others, all}."""
        if isinstance(spec, int):
            return spec
        if not {"tag", "cities", "colonies", "floaters", "eventsPlayed"} & set(spec):
            raise ValueError(f"Montant inconnu : {spec}")
        n = 0
        if "tag" in spec:
            wanted = spec["tag"] if isinstance(spec["tag"], list) else [spec["tag"]]
            if spec.get("others") or spec.get("all"):
                n += sum(q.tags(t) for t in wanted for q in self.players if q is not p)
            if not spec.get("others"):
                n += sum(p.tags(t) for t in wanted) + p.tags("wild")
        if "cities" in spec:
            n += self.cities(on_mars=spec["cities"].get("where") == "onmars")
        if "colonies" in spec:
            n += self.colony_count(None if spec.get("all") else p.index)
        if "floaters" in spec:
            n += self.floaters(p)
        if "eventsPlayed" in spec:
            n += sum(q.events() for q in self.players)
        return n // spec.get("per", 1) * spec.get("each", 1)

    def floaters(self, p):
        return sum(p.card_resources(c) for c in self.holders(p, "Floater"))

    # ------------------------------------------------------- ressources de cartes
    def add_resource(self, p, name, n):
        p.resources[name] = max(0, p.resources.get(name, 0) + n)
        if n > 0:
            extensions().on_resource(self, p, name, n)

    def attacked(self, p, q):
        if q is not None and q is not p:
            q.attackers.add(p.index)

    def holders(self, p, rtype, minimum=0, any_type=False, tag=None):
        return [c for c in p.played if c.get("resourceType") and (tag is None or tag in c["tags"])
                and (any_type or c["resourceType"] == rtype) and p.card_resources(c) >= minimum]

    def add_to_any(self, p, spec, card=None):
        rtype, n = spec.get("type"), self.count(p, spec.get("count", 1))
        if n <= 0:
            return
        cards = self.holders(p, rtype, spec.get("min", 0), any_type=rtype is None, tag=spec.get("tag"))
        self.choose(p, f"Ajouter {n} ressource(s) à quelle carte ?",
                    [(c["name"], lambda c=c: self.add_resource(p, c["name"], n), c, p) for c in cards])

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
        return [q for q in self.players if q.prod[res] - n >= (0 if q.bot else floor)]

    def decrease_production(self, p, res, n, steal=False):
        def hit(q):
            if q is not None:
                self.attacked(p, q)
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
            if q.bot:  # ses ressources sont toutes des M€
                self.note(f"MarsBot perd {min(n, q.money)} M€", q, "attack")
                self.attacked(p, q)
                self.plants_removed = True
                q.res["plants"] -= n
                return
            lost = min(n, q.res["plants"])
            q.res["plants"] -= lost
            if q is not p:
                self.attacked(p, q)
                self.plants_removed = True
            self.note(f"{q.name} perd {lost} plantes", q, "attack")
        options = [(f"{q.name} : -{min(n, q.res['plants'])} {'M€' if q.bot else 'plantes'}", lambda q=q: hit(q))
                   for q in self.plant_targets(p) if q is not p]
        if options:
            self.choose(p, "Retirer des plantes ?", options + [("Ne rien retirer", lambda: None)])

    # --------------------------------------------------------- comportements
    def can_behavior(self, p, card, b):
        if "or" in b:
            return any(self.can_behavior(p, card, x) for x in b["or"]["behaviors"])
        if self.reds() and not self.can_afford_tr(p, self.tr_steps(p, card, b), self._due):
            return False
        send = b.get("turmoil", {}).get("sendDelegates")
        if send and self.turmoil.reserve[p.index] < (1 if send.get("manyParties") else self.count(p, send["count"])):
            return False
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
                  "isolated": "isolated", "away-from-cities": "city"}.get(b["tile"]["on"], "land")
            if not self.spaces_for(p, on):
                return False
        add = b.get("addResourcesToAnyCard")
        if isinstance(add, dict) and add.get("mustHaveCard"):
            if not self.holders(p, add.get("type"), add.get("min", 0), any_type="type" not in add,
                                tag=add.get("tag")):
                return False
        build = b.get("colonies", {}).get("buildColony")
        if build is not None and not self.open_colonies(p, build.get("allowDuplicates")):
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
        politics = b.get("turmoil", {})
        if politics.get("influenceBonus"):
            bonus = self.turmoil.influence_bonus
            bonus[p.index] = bonus.get(p.index, 0) + politics["influenceBonus"]
        if "sendDelegates" in politics:
            send = politics["sendDelegates"]
            self.later(lambda: self.turmoil.send_many(p, self.count(p, send["count"]), send.get("manyParties", False)))
        if "ocean" in b:
            where = "land" if b["ocean"].get("on") == "land" else "ocean"
            for _ in range(b["ocean"].get("count", 1)):
                self.later(self.place_ocean, p, where, None, b["ocean"].get("firstPlayerPlaces", False))
        colonies = b.get("colonies", {})
        p.trade_offset += colonies.get("tradeOffset", 0)
        p.trade_discount += colonies.get("tradeDiscount", 0)
        p.fleets += colonies.get("addTradeFleet", 0)
        if "buildColony" in colonies:
            self.later(self.build_colony, p, colonies["buildColony"].get("allowDuplicates", False))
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
                  "isolated": "isolated", "away-from-cities": "city"}.get(spec["on"], "land")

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
            self.add_resource(p, card["name"], self.count(p, b["addResources"]))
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
            if "floaters" in r and self.floaters(p) < r["floaters"]:
                return False
            if "party" in r and not self.turmoil.supports(p, r["party"]):
                return False
            if "chairman" in r and self.turmoil.chairman != p.index:
                return False
            if "partyLeader" in r and self.turmoil.leaders(p) < r["partyLeader"]:
                return False
            if "tr" in r and p.tr < r["tr"]:
                return False
            if "colonies" in r:
                have = self.colony_count(p.index)
                if (have > r["colonies"]) if high else (have < r["colonies"]):
                    return False
            if "resourceTypes" in r:
                kinds = {c["resourceType"] for c in self.holders(p, None, 1, any_type=True)}
                if sum(v > 0 for v in p.res.values()) + len(kinds) < r["resourceTypes"]:
                    return False
            if "plantsRemoved" in r and not self.plants_removed:
                return False
        if card.get("nextTo"):  # une ville (à soi, sauf « all ») à côté d'un océan
            whose = any(r.get("all") for r in card["requirements"])
            if not any(c["tile"] in ("city", "capital") and (whose or c["owner"] == p.index)
                       and any(n["tile"] == "ocean" for n in self.neighbours(c)) for c in self.cells.values()):
                return False
        return deficit <= p.tags("wild")

    def can_play(self, p, card, free_cost=False):
        import special
        if not self.requirement_ok(p, card):
            return False
        pay = None if free_cost else self.card_payment(p, card)
        if not free_cost and pay is None:
            return False
        if card["type"] == "prelude" and card.get("startingMegaCredits", 0) < 0:
            gain = card.get("behavior", {}).get("stock", {}).get("megacredits", 0)
            if self.money(p) + gain < -card["startingMegaCredits"]:
                return False
        self._due = pay["megacredits"] + pay.get("heat", 0) if pay else 0
        try:
            if not self.can_behavior(p, card, card.get("behavior", {})):
                return False
        finally:
            self._due = 0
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
        pay = self.card_payment(p, card, wanted)
        if pay is None or not self.can_play(p, card):
            raise ValueError("Carte injouable ou paiement insuffisant")
        if self.reds() and "or" not in card.get("behavior", {}) and not self.can_afford_tr(
                p, self.tr_steps(p, card, card.get("behavior", {})), pay["megacredits"] + pay.get("heat", 0)):
            raise ValueError("Rouges au pouvoir : gardez 3 M€ par NT gagné, en payant avec moins de M€")
        self.note(f"{p.name} joue {card['name']}", p, "play", card["name"])
        self.spend(p, pay)
        p.hand.pop(index)
        p.next_discount = p.next_bonus = 0
        self.put_in_play(p, card)

    def play_prelude(self, p, card):
        p.boosted = False  # chaque prélude est une action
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
        if self.reds() and not self.can_afford_tr(p, self.tr_steps(p, card, a), spend.get("megacredits", 0)):
            return False
        if "turmoil" in a and not self.turmoil.reserve[p.index]:
            return False
        for res, n in spend.items():
            if res == "resourcesHere" and p.card_resources(card) < n:
                return False
            if res == "megacredits" and self.payment(
                    p, n, spend.get("canUseSteel", False), spend.get("canUseTitanium", False)) is None:
                return False
            if res in RES and res != "megacredits" and p.res[res] < n:
                return False
            if res == "resourceFromAnyCard" and not self.holders(p, n["type"], n.get("count", 1)):
                return False
        if "production" in a and not self.can_behavior(p, card, a):
            return False
        if "ocean" in a and not self.steps_left("oceans"):
            return False
        g = a.get("global", {})
        if g and not a.get("stock") and not any(self.steps_left(k) for k in g):
            return False
        r = a.get("removeResourcesFromAnyCard")
        if r and not self.solo and not self.removable(p, r["type"]):
            return False
        add = a.get("addResourcesToAnyCard")
        if add and not self.holders(p, add.get("type"), any_type="type" not in add, tag=add.get("tag")):
            return False
        if "drawCard" in a and isinstance(a["drawCard"], dict) and a["drawCard"].get("pay") \
                and not (self.deck or self.discard):
            return False
        return True

    def ways(self, p, card):
        """Façons d'utiliser une action bleue : (numéro de l'option ou None, libellé, prix en M€, acier ?, titane ?)."""
        import special
        name = card["name"]
        if name in special.PRICES:
            return [(None, name, *special.PRICES[name], False)]
        if name in special.ACTIONS or "action" not in card:
            return []
        a = card["action"]
        rows = enumerate(a["or"]["behaviors"]) if "or" in a else [(None, a)]
        spend = lambda x, k: x.get("spend", {}).get(k, False)
        return [(i, describe_behavior(x), spend(x, "megacredits") or 0, spend(x, "canUseSteel"), spend(x, "canUseTitanium"))
                for i, x in rows if self.can_action_data(p, card, x)]

    def check_action(self, p, card, wanted, choice):
        """Refuse un choix ou un paiement impossible avant de toucher à quoi que ce soit."""
        way = next((w for w in self.ways(p, card) if w[0] == choice), None)
        if way is None or wanted is not None and self.payment(p, way[2], way[3], way[4], wanted=wanted) is None:
            raise ValueError("Paiement impossible")

    def do_action(self, p, card, a):
        if "or" in a and self.chosen is not None:  # option déjà choisie à l'écran, avec son paiement
            a = a["or"]["behaviors"][self.chosen]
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
        own = spend.get("resourceFromAnyCard")
        if own:
            n = own.get("count", 1)
            self.choose(p, f"Retirer {n} ressource(s) de quelle carte ?",
                        [(c["name"], lambda c=c: (self.add_resource(p, c["name"], -n),
                                                  self.apply_behavior(p, card, effects)), c, p)
                         for c in self.holders(p, own["type"], n)])
            return
        r = a.get("removeResourcesFromAnyCard")
        if r:
            options = [(f"{c['name']} ({q.name})", lambda q=q, c=c: (
                self.attacked(p, q), self.add_resource(q, c["name"], -1), self.apply_behavior(p, card, effects)), c, q)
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

    def has_standard(self, key):
        return {"venus": self.with_venus, "colony": self.with_colonies}.get(key, True)

    def can_standard(self, p, key):
        if not self.has_standard(key):
            return False
        if key == "sell":
            return bool(p.hand)
        due = max(0, self.standard_cost(p, key) - 2 * p.resources.get("Spire", 0))  # Spire : 2 M€ par science
        if self.money(p) < due:
            return False
        if self.reds() and not self.can_afford_tr(p, self.standard_steps(p, key), due):
            return False
        if key == "asteroid":
            return self.temperature < 8
        if key == "venus":
            return self.venus < 30
        if key == "colony":
            return bool(self.open_colonies(p))
        if key == "aquifer":
            return self.oceans < 9
        if key == "city":
            return bool(self.spaces_for(p, "city"))
        if key == "greenery":
            return bool(self.spaces_for(p, "greenery"))
        return True

    def standard_steps(self, p, key):
        gains = {"asteroid": {"global": {"temperature": 1}}, "venus": {"global": {"venus": 1}}, "aquifer": {"ocean": {}},
                 "greenery": {"greenery": {}}}.get(key, {})
        return self.tr_steps(p, {"name": ""}, gains)

    def standard(self, p, key, science=None):
        """science : ressources de Spire dépensées, à 2 M€ chacune (demandé au joueur s'il en a)."""
        import special
        cost, stock = self.standard_cost(p, key), p.resources.get("Spire", 0)
        if science is None and stock and cost:
            reserve = 3 * self.standard_steps(p, key) if self.reds() else 0
            most = min(stock, (cost + 1) // 2)
            least = min(most, max(0, (cost + reserve - self.money(p) + 1) // 2))
            self.choose(p, f"Spire : combien de sciences dépenser pour ce projet à {cost} M€ ?",
                        [(f"{n} science(s) et {max(0, cost - 2 * n)} M€", lambda n=n: self.standard(p, key, n))
                         for n in range(least, most + 1)])
            return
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
        if science:
            self.add_resource(p, "Spire", -science)
        self.pay(p, max(0, cost - 2 * (science or 0)))
        special.on_standard(self, p, key)
        if key == "power":
            p.prod["energy"] += 1
        elif key == "asteroid":
            self.raise_global(p, "temperature", 1)
        elif key == "venus":
            self.raise_global(p, "venus", 1)
        elif key == "colony":
            self.later(self.build_colony, p)
        elif key == "aquifer":
            self.later(self.place_ocean, p)
        elif key == "greenery":
            self.later(self.place_greenery, p)
        elif key == "city":
            p.prod["megacredits"] += 1
            self.later(self.place_city, p)

    # ------------------------------------------------------- jalons, récompenses
    def measure(self, p, counter):
        return p.strength(counter) if p.bot else self.measure_board(p, counter)

    def measure_board(self, p, counter):
        kind, _, arg = counter.partition(":")
        if kind == "tag":
            return p.tags(arg, wild=self.stage == "actions" and p.index == self.active)
        if kind == "tags":
            return sum(p.tags(t) for t in arg.split("+")) + (p.tags("wild") if self.stage == "actions" and p.index == self.active
                                                             and not p.bot else 0)
        if kind == "production":
            return sum(p.prod[r] for r in arg.split("+"))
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
            return sum(c["row"] >= len(self.board["rows"]) - 2 for c in mine)
        if kind == "south_tiles":
            return sum(c["row"] > len(self.board["rows"]) // 2 for c in mine)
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
        if kind == "floaters":
            return self.floaters(p)
        if kind == "events":
            return p.events()
        if kind == "card_resources":
            return sum(p.card_resources(c) for c in p.played if c.get("resourceType"))
        if kind == "hand":
            return len(p.hand)
        if kind == "colonies":
            return self.colony_count(p.index)
        if kind == "towns":
            return self.colony_count(p.index) + self.cities(p.index)
        if kind == "special_tiles":
            return sum(self.is_special(c) for c in mine)
        if kind == "tile_kinds":
            return (self.cities(p.index) > 0) + (self.greeneries(p.index) > 0) + any(self.is_special(c) for c in mine)
        if kind == "near_special":  # le réseau neuronal de MarsBot ne compte que pour lui
            return sum(any(self.is_special(n) and (p.bot or n.get("card") != "Neural Instance") for n in self.neighbours(c))
                       for c in mine)
        if kind == "volcanic_tiles":
            return sum(self.by_volcano(c) for c in mine)
        if kind == "edge_tiles":
            return sum(self.on_edge(c) for c in mine)
        if kind == "inland_tiles":
            return sum(all(n["tile"] != "ocean" for n in self.neighbours(c)) for c in mine)
        if kind == "largest_group":
            left, best = {c["id"] for c in mine}, 0
            while left:
                group = [left.pop()]
                for key in group:
                    around = {n["id"] for n in self.neighbours(self.cells[key])} & left
                    left -= around
                    group += sorted(around)
                best = max(best, len(group))
            return best
        if kind == "resource_kinds":
            return len({c["resourceType"] for c in self.holders(p, None, 1, any_type=True)})
        if kind == "all_kinds":
            return sum(p.res[r] > 0 for r in RES) + self.measure_board(p, "resource_kinds")
        if kind == "bio_resources":
            return sum(p.card_resources(c) for t in ("Animal", "Microbe") for c in self.holders(p, t))
        if kind == "planet_tags":
            counts = [p.tags(t) for t in ("earth", "venus", "jovian")]
            for _ in range(p.tags("wild") if wild else 0):
                counts[counts.index(min(counts))] += 1
            return min(counts)
        if kind == "full_stock":
            return sum(p.res[r] >= 3 for r in RES)
        if kind == "delegates":
            return 7 - self.turmoil.reserve[p.index] if self.turmoil else 0
        if kind == "cheap_cards":
            return sum(c["type"] in ("automated", "active") and c.get("cost", 0) <= 10 for c in p.played)
        if kind == "played_cards":
            return sum(c["type"] in ("automated", "active", "event") for c in p.played)
        raise ValueError(f"Compteur inconnu : {counter}")

    @staticmethod
    def is_special(cell):
        return cell["tile"] in ("special", "capital")

    def by_volcano(self, cell):
        return cell["kind"] == "volcanic" or any(n["kind"] == "volcanic" for n in self.neighbours(cell))

    def on_edge(self, cell):
        rows = self.board["rows"]
        return cell["row"] in (0, len(rows) - 1) or cell["col"] in (0, rows[cell["row"]] - 1)

    def can_claim(self, p, i):
        m = self.milestones[i]
        if m["counter"] == "full_stock" and self.money(p) < self.milestone_cost(p) + (6 if p.has("Helion") else 3):
            return False  # Marchand : il doit rester 3 de chaque après avoir payé
        return (not self.solo and i not in self.claimed and len(self.claimed) < 3
                and self.money(p) >= self.milestone_cost(p) and self.measure(p, m["counter"]) >= m["min"])

    def can_fund(self, p, i):
        return (not self.solo and i not in self.funded and len(self.funded) < 3
                and self.money(p) >= self.award_cost(p))

    def milestone_cost(self, p):
        return 0 if p.has("Nirgal Enterprises") else 8

    def award_cost(self, p):
        return 0 if p.has("Nirgal Enterprises") else AWARD_COSTS[min(len(self.funded), 2)]

    def claim(self, p, i):
        self.note(f"{p.name} revendique le jalon {self.milestones[i]['name']}", p, "milestone")
        self.pay(p, self.milestone_cost(p))
        self.claimed[i] = p.index

    def fund_award(self, p, i, free=False):
        self.note(f"{p.name} finance la récompense {self.awards[i]['name']}", p, "award")
        if not free:
            self.pay(p, self.award_cost(p))
        self.funded[i] = p.index

    # --------------------------------------------------------------- tour de jeu
    def due(self, p, action):
        """Prix en M€ d'une action qui ne se paie ni en acier ni en titane ; None pour les autres."""
        kind = action["type"]
        if kind == "standard" and action["key"] != "sell":
            return self.standard_cost(p, action["key"])
        if kind == "milestone":
            return self.milestone_cost(p)
        if kind == "award":
            return self.award_cost(p)
        if kind == "delegate":
            return self.turmoil.lobby_cost(p)
        if kind == "policy":
            return 10
        if kind == "trade" and action["pay"] == "megacredits":
            return self.trade_costs(p)["megacredits"]
        return None

    def turn_actions(self):
        """Actions possibles du joueur actif quand aucune décision n'est en attente."""
        if self.over or self.queue or self.stage != "actions":
            return []
        p = self.players[self.active]
        acts = [{"type": "play", "index": i} for i, c in enumerate(p.hand) if self.can_play(p, c)]
        acts += [{"type": "standard", "key": k} for k in STANDARDS if self.can_standard(p, k)]
        if p.res["plants"] >= self.plant_cost(p) and self.spaces_for(p, "greenery") \
                and (not self.reds() or self.can_afford_tr(p, self.tr_steps(p, {"name": ""}, {"greenery": {}}))):
            acts.append({"type": "plants"})
        if p.res["heat"] >= 8 and self.steps_left("temperature") and (not self.reds() or self.can_afford_tr(
                p, self.tr_steps(p, {"name": ""}, {"global": {"temperature": 1}}), 8 if p.has("Helion") else 0)):
            acts.append({"type": "heat"})
        acts += [{"type": "card", "name": c["name"]} for c in p.played
                 if ("action" in c or c["name"] in special_actions())
                 and c["name"] not in p.used and self.can_action(p, c)]
        acts += [{"type": "milestone", "index": i} for i in range(len(self.milestones)) if self.can_claim(p, i)]
        acts += [{"type": "award", "index": i} for i in range(len(self.awards)) if self.can_fund(p, i)]
        acts += [{"type": "trade", "index": i, "pay": k} for i, k in self.trade_options(p)]
        acts += self.turmoil.actions(p) if self.turmoil else []
        if p.actions_done and not self.solo:
            acts.append({"type": "end"})
        acts.append({"type": "pass"})
        return acts

    def plant_cost(self, p):
        return 8 - sum(c.get("behavior", {}).get("greeneryDiscount", 0) for c in p.played)

    def act(self, action):
        wanted, choice = action.get("payment"), action.get("choice")
        base = {k: v for k, v in action.items() if k not in ("payment", "choice")}
        if base not in self.turn_actions():
            raise ValueError("Action impossible")
        p, kind = self.players[self.active], action["type"]
        if kind == "card" and (wanted is not None or choice is not None):
            self.check_action(p, next(c for c in p.played if c["name"] == action["name"]), wanted, choice)
        p.boosted = False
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
                    self.wanted, self.chosen = wanted, choice
                    try:
                        self.use_card(p, action["name"])
                    finally:
                        self.wanted = self.chosen = None
                elif kind == "milestone":
                    self.claim(p, action["index"])
                elif kind == "delegate":
                    self.turmoil.lobby(p, action["party"])
                elif kind == "policy":
                    self.turmoil.use_policy(p)
                elif kind == "trade":
                    self.trade(p, action["index"], action["pay"])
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
            if p.bot:
                if p.actions_done or p.passed:
                    self.next_turn()
                    if self.stage == "actions":
                        self.start_turn()
                else:
                    p.actions_done = 1
                    self._collect(p.take_turn)
            elif p.first_actions:
                self.start_turn()
            elif p.actions_done >= 2 and not self.solo:
                self.next_turn()
                if self.stage == "actions":
                    self.start_turn()
            else:
                return False
        elif self.stage == "production":
            if not self.ask_supercapacitors():
                self.production()
        elif self.stage == "solar":
            self.next_generation()
        else:
            self.finish()
        return True

    def start_turn(self):
        """Actions imposées par la corporation au premier tour."""
        p = self.players[self.active]
        if p.first_actions:
            p.boosted = False
            self._collect(p.first_actions.pop(0))
            p.actions_done += 1

    def production(self):
        end = (self.generation >= self.last_generation) if self.solo else self.terraformed()
        self.record(str(self.generation))
        self.note("Derniers revenus" if end else f"— Génération {self.generation + 1} : revenus —", kind="income")
        for p in self.players:
            if p.bot:
                p.passed, p.actions_done = False, 0
                continue
            kept, p.keep_energy = min(p.keep_energy or 0, p.res["energy"]), None
            p.res["heat"] += p.res["energy"] - kept
            p.res["energy"] = kept
            p.res["megacredits"] = max(0, p.res["megacredits"] + p.prod["megacredits"] + p.tr)
            for r in RES[1:]:
                p.res[r] += p.prod[r]
            p.passed, p.actions_done, p.tr_raised, p.tr_blocked = False, 0, False, False
            p.used, p.attackers = set(), set()
        self.plants_removed = False
        if end:
            self.stage = "final_greenery"
            for i in range(len(self.players)):
                p = self.players[(self.first + i) % len(self.players)]
                self.later(p.final_greeneries) if p.bot else self.later(self.final_greenery, p)
            return
        if self.automa and self.generation == self.last_generation:
            self.lost = True  # Mars n'est pas prête à temps
            self.finish()
            return
        if self.with_venus or self.with_colonies or self.turmoil:
            self.stage = "solar"
            self.solar_phase()
        else:
            self.next_generation()

    def ask_supercapacitors(self):
        """Supercapacitors : l'énergie n'est transformée en chaleur que si le joueur le veut."""
        asked = False
        for p in self.players:
            if p.has("Supercapacitors") and p.res["energy"] and p.keep_energy is None:
                def keep(n, p=p):
                    p.keep_energy = n
                self.choose(p, "Supercapacitors : combien d'énergie garder (le reste devient de la chaleur) ?",
                            [(str(n), lambda n=n, keep=keep: keep(n)) for n in range(p.res["energy"] + 1)], False)
                asked = True
        return asked

    def solar_phase(self):
        """Fin de génération des extensions : gouvernement mondial (Vénus), puis colonies."""
        if self.with_venus:
            self.world_government(self.players[self.first])
        for t in self.colony_tiles:
            t["visitor"] = None
            if t["active"]:
                t["track"] = min(6, t["track"] + 1)
        for q in self.players:
            q.trades = 0
        if self.turmoil:
            self.later(self.turmoil.phase)

    def world_government(self, p):
        """Le joueur fait progresser un paramètre au nom du gouvernement mondial."""
        def up(name, title):
            self.government = True
            if name == "oceans":
                self.later(self.place_ocean, p)
            else:
                self.note(f"Le gouvernement mondial augmente {title}", None, "government")
                self.raise_global(p, name, 1)
            self.later(self.end_government)
        names = {"temperature": "la température", "oxygen": "l'oxygène", "oceans": "les océans", "venus": "Vénus"}
        self.choose(p, f"{p.name}, gouvernement mondial : que faire progresser (sans NT ni bonus) ?",
                    [(t[0].upper() + t[1:], lambda k=k, t=t: up(k, t)) for k, t in names.items() if self.can_progress(k)],
                    auto=False)

    def can_progress(self, name):
        return self.steps_left(name) > 0 and (name != "venus" or self.with_venus)

    def end_government(self):
        self.government = False

    # ---------------------------------------------------------------- colonies
    def colony_count(self, owner=None):
        return sum(owner is None or o == owner for t in self.colony_tiles for o in t["owners"])

    def open_colonies(self, p, duplicates=False):
        return [t for t in self.colony_tiles if t["active"] and len(t["owners"]) < 3
                and (duplicates or p.index not in t["owners"])]

    def build_colony(self, p, duplicates=False, only=None):
        def build(t):
            self.note(f"{p.name} installe une colonie sur {t['name']}", p, "colony")
            spec = COLONIES[t["name"]]
            self.colony_gain(p, t, spec["build"][0], spec["build"][1])
            t["owners"].append(p.index)
            t["track"] = max(t["track"], len(t["owners"]))
            for q in self.players:
                if q.has("Colony Trade Hub"):
                    q.res["megacredits"] += 2
        self.choose(p, "Où installer votre colonie ?",
                    [(f"{t['name']} : {COLONIES[t['name']]['buildText']}", lambda t=t: build(t))
                     for t in self.open_colonies(p, duplicates) if only is None or t["name"] in only])

    def colony_gain(self, p, t, kind, n):
        """Bonus d'une tuile : production, ressource, cartes, océan ou ressources sur une carte."""
        if kind.startswith("prod:"):
            p.prod[kind[5:]] += n
        elif kind in RES:
            p.res[kind] += n
        elif kind == "ocean":
            self.later(self.place_ocean, p)
        elif kind == "cards":
            p.hand += self.draw(n)
        elif kind == "swap":
            p.hand += self.draw(1)
            self.later(self.discard_cards, p, 1)
        elif kind == "resource":
            self.later(self.add_to_any, p, {"type": COLONIES[t["name"]]["resource"], "count": n})

    def discard_cards(self, p, n):
        def then(sel):
            for o in sel:
                p.hand.remove(o["card"])
                self.discard.append(o["card"])
        n = min(n, len(p.hand))
        self.ask(p, f"Défaussez {n} carte(s)", [{"card": c} for c in p.hand], then, n, n, kind="cards")

    def trade_costs(self, p):
        """Moyens de payer un commerce : {ressource: coût}."""
        costs = {k: max(0, n - p.trade_discount) for k, n in (("megacredits", 9), ("energy", 3), ("titanium", 3))}
        out = {k: n for k, n in costs.items() if (self.money(p) if k == "megacredits" else p.res[k]) >= n}
        if p.resources.get("Titan Floating Launch-pad") and "Titan Floating Launch-pad" not in p.used:
            out["floater"] = 1
        return out

    def trade_options(self, p):
        if p.trades >= p.fleets:
            return []
        costs = self.trade_costs(p)
        return [(i, k) for i, t in enumerate(self.colony_tiles) if t["active"] and t["visitor"] is None
                for k in costs]

    def trade(self, p, index, how):
        t, cost = self.colony_tiles[index], self.trade_costs(p)[how]
        self.note(f"{p.name} commerce avec {t['name']}", p, "trade")
        if how == "megacredits":
            self.pay(p, cost)
        elif how == "floater":
            self.add_resource(p, "Titan Floating Launch-pad", -1)
            p.used.add("Titan Floating Launch-pad")
        else:
            p.res[how] -= cost
        t["visitor"] = p.index
        p.trades += 1
        steps = min(p.trade_offset, 6 - t["track"])
        spec = COLONIES[t["name"]]

        def go(extra):
            t["track"] += extra
            kind, amounts = spec["trade"]
            if isinstance(kind, list):  # Europe : le type de production dépend du curseur
                kind = kind[t["track"]]
            if amounts[t["track"]]:
                self.colony_gain(p, t, kind, amounts[t["track"]])
            for owner in t["owners"]:
                self.colony_gain(self.players[owner], t, *spec["owner"])
            t["track"] = len(t["owners"])
            if p.has("Venus Trade Hub"):
                p.res["megacredits"] += 3
        if steps and isinstance(spec["trade"][0], list):
            self.choose(p, f"{t['name']} : avancer le curseur avant de commercer ?",
                        [(f"{'Avancer de ' + str(s) if s else 'Ne pas avancer'} : {FR[spec['trade'][0][t['track'] + s][5:]]}, production +1", lambda s=s: go(s))
                         for s in (0, steps)], auto=False)
        else:
            go(steps)

    def next_generation(self):
        self.generation += 1
        self.first = (self.first + 1) % len(self.players)
        self.stage = "research"
        if self.automa:
            self.automa.deal()
        order = [self.players[(self.first + i) % len(self.players)] for i in range(len(self.players))
                 if not self.players[(self.first + i) % len(self.players)].bot]

        def buy(hands=None):
            for p in order:
                if self.parallel:
                    self.research(p, hands[p.index] if hands else None)
                else:
                    self.later(self.research, p, hands[p.index] if hands else None)
        if self.draft:
            self.later(self.draft_cards, [self.draw(4) for _ in self.players],
                       [[] for _ in self.players], buy,
                       None, self.draft_way())
        else:
            buy()

    def draft_way(self):
        """1 : à gauche, vers le joueur suivant (générations impaires) ; -1 : à droite (paires)."""
        odd = self.generation % 2 == 1
        return 1 if odd == (self.rules > 1) else -1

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
        if self.automa:
            self.active = self.humans[0].index  # l'écran reste celui du joueur
        self.record("Fin")
        self.note(f"Fin de la partie : {self.result()}", kind="end")

    def result(self):
        """Qui a gagné, en une phrase."""
        if self.automa:
            mine, bot = self.score(self.players[0])["total"], self.score(self.automa)["total"]
            if self.lost:
                return "Mars n'est pas prête à temps, MarsBot gagne."
            return f"{self.players[0].name} bat MarsBot, {mine} à {bot} !" if mine > bot else \
                f"égalité à {mine} points, MarsBot l'emporte." if mine == bot else f"MarsBot gagne, {bot} à {mine}."
        if self.solo:
            return "Mars est terraformée, gagné !" if self.terraformed() else "Mars n'est pas terraformée, perdu."
        marks = [(self.score(p)["total"], p.res["megacredits"]) for p in self.players]
        best = max(marks)
        first = [p.name for p, m in zip(self.players, marks) if m == best]
        if len(first) > 1:
            return f"égalité entre {', '.join(first[:-1])} et {first[-1]}, {best[0]} points."
        tied = sum(m[0] == best[0] for m in marks) > 1
        return f"victoire de {first[0]}, {best[0]} points" + (" (départage aux M€)." if tied else ".")

    # -------------------------------------------------------------------- score
    def card_points(self, p, card):
        v = card.get("victoryPoints")
        if v is None:
            return 0
        if isinstance(v, (int, float)):
            return v
        here = p.card_resources(card)
        if v == "special" and card["name"] == "St. Joseph of Cupertino Mission":
            return sum(bool(c.get("cathedral")) for c in self.cells.values())
        if v == "special":  # Search For Life
            return 3 if here else 0
        if "colonies" in v:
            return self.colony_count() // v.get("per", 1)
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

    def award_points(self, i):
        """Pour chaque joueur, sa valeur dans une récompense et ses points : 5 au premier, 2 au second dès 3 joueurs."""
        values = [self.measure(q, self.awards[i]["counter"]) for q in self.players]
        best, second = max(values), sorted(values)[-2] if len(values) > 2 else None
        return [(v, 5 if v == best else 2 if v == second and values.count(best) == 1 else 0) for v in values]

    def score_details(self):
        """D'où viennent les points des jalons, des récompenses et des cartes."""
        cards = []
        for p in self.players:
            own = [[c["name"], self.card_points(p, c)] for c in p.played if c.get("victoryPoints") is not None]
            if self.vermin:
                own.append(["Vermin : -1 par ville", -self.cities(p.index)])
            if p.bot and p.points()["Cartes"]:
                own.append(["Cartes révélées à points positifs", p.points()["Cartes"]])
            cards.append(sorted(own, key=lambda x: -x[1]))
        return {"milestones": [[self.milestones[i]["name"], owner] for i, owner in self.claimed.items()],
                "awards": [{"name": self.awards[i]["name"], "by": by, "rows": sorted(
                    ([k, v, pts] for k, (v, pts) in enumerate(self.award_points(i))), key=lambda x: -x[1])}
                    for i, by in self.funded.items()],
                "cards": cards}

    def score(self, p):
        parts = {"NT": p.tr, "Jalons": 5 * sum(w == p.index for w in self.claimed.values()),
                 "Récompenses": 0,
                 "Forêts": self.greeneries(p.index), "Villes": 0,
                 "Cartes": sum(self.card_points(p, c) for c in p.played)}
        if p.bot:
            own = p.points()
            parts["Cartes"] += own.pop("Cartes")
            parts.update(own)
        if self.vermin:
            parts["Cartes"] -= self.cities(p.index)
        for c in self.cells.values():
            if c["owner"] == p.index and c["tile"] in ("city", "capital"):
                parts["Villes"] += sum(n["tile"] == "greenery" for n in self.neighbours(c))
        for i in self.funded:
            parts["Récompenses"] += self.award_points(i)[p.index][1]
        if self.turmoil:
            parts["Politique"] = self.turmoil.points(p)
        parts["total"] = sum(parts.values())
        return parts


def discounts(card):
    """Les remises d'une carte (Space Lanes en a trois)."""
    d = card.get("cardDiscount") or []
    return d if isinstance(d, list) else [d]


def extensions():
    import extensions as module
    return module


def turmoil():
    import special  # noqa: F401  (chargé d'abord : turmoil.py complète ses tables)
    import turmoil as module
    return module


def automa_module():
    import automa as module
    return module


def special_actions():
    import special
    return special.ACTIONS


def describe_behavior(b):
    from texts import choice_text
    return choice_text(b)

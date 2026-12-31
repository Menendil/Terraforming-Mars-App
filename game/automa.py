"""MarsBot, l'adversaire automatique (extension Automa), pour une partie à un seul joueur.

Règles : livret « Automa » de FryxGames et implémentation de terraforming-mars/terraforming-mars.
Il ne paie rien et ne choisit rien : à son tour il révèle une carte, et chaque badge fait avancer une de ses pistes."""
from engine import CELL_PRICE, RES, Player, load
from extensions import on_goal

LEVELS = {"easy": "facile", "normal": "normal", "hard": "difficile", "brutal": "brutal"}
SIZE = 18  # dernière case d'une piste

# Case atteinte -> effet. trN : NT ; + : avance encore d'une case ; >badge : avance cette autre piste ;
# venus et floater : sans effet, faute de la mécanique de Vénus.
_BUILDING = ". . ocean . . tr2 temperature milestone greenery award city . ocean . greenery city temperature . tr5"
_SPACE = ". + . temperature . ocean city venus milestone temperature . tr3 ocean . temperature . tr4 . tr6"
_EVENT = ". + . ocean greenery + floater + ocean tr3 award . tr4 temperature greenery + temperature2 . tr5"
_JOVIAN_SCIENCE = ". + floater + city floater greenery . tr2 milestone temperature ocean tr3 temperature tr4 + . temperature tr7"
_ENERGY = ". + . tr3 . temperature + milestone . temperature greenery + ocean . city greenery . temperature tr8"
_EARTH = ". city . . tr3 city . + city award + city greenery tr4 greenery + . city tr7"
_PLANT = ". . . greenery . greenery greenery + . ocean award temperature tr3 greenery greenery ocean greenery . tr6"

BOARDS = {
    "Tharsis": [
        ("building", ". . ocean . . tr2 temperature milestone greenery award city >space ocean . greenery city temperature . tr5"),
        ("space", _SPACE), ("event", _EVENT),
        ("science", ". + . + city . greenery . tr2 milestone temperature ocean tr3 temperature tr4 + . temperature tr7"),
        ("power jovian", ". + floater tr3 floater temperature + milestone . temperature greenery + ocean . city greenery . temperature tr8"),
        ("earth city", _EARTH), ("plant animal microbe", _PLANT)],
    "Hellas": [
        ("building", _BUILDING), ("space", _SPACE), ("event", _EVENT), ("science jovian", _JOVIAN_SCIENCE),
        ("power", ". + + tr3 . temperature + milestone . temperature greenery + ocean . city greenery . temperature tr8"),
        ("earth city", _EARTH), ("plant animal microbe", _PLANT)],
    "Elysium": [
        ("building", ". . ocean . >power . temperature milestone greenery award city . ocean >power greenery city temperature . tr5"),
        ("space", ". + . temperature . ocean city venus milestone temperature . tr4 ocean . temperature . tr5 . tr6"),
        ("event", ". + . ocean greenery + floater + ocean tr3 award . tr5 temperature greenery + temperature2 . tr5"),
        ("science jovian", ". + floater + city floater greenery >power tr3 milestone temperature ocean tr4 temperature tr5 + . temperature tr7"),
        ("power", _ENERGY),
        ("earth city", ". city . . . city . + city award + city greenery tr4 greenery + . city tr7"),
        ("plant animal microbe", ". . . greenery . greenery greenery + . ocean award temperature tr4 greenery greenery ocean greenery . tr6")],
    "Utopia Planitia": [
        ("building", ". . ocean . . tr2 temperature milestone greenery award city . ocean . greenery city temperature . tr5"),
        ("space", ". . . temperature + . city venus milestone temperature ocean tr2 ocean . temperature . tr4 . tr6"),
        ("event", ". + . ocean greenery + floater + ocean tr3 award . tr4 temperature greenery + temperature2 . tr5"),
        ("science", ". + . . city greenery milestone . tr2 + temperature ocean tr3 temperature tr4 + . temperature tr7"),
        ("power jovian", ". + floater tr3 floater temperature + milestone . temperature greenery + ocean . city greenery . temperature tr8"),
        ("earth city", ". city . . tr3 city . + city award + city greenery tr4 greenery + . city tr7"),
        ("plant animal microbe", ". . . greenery . greenery greenery . . ocean award temperature tr3 greenery greenery ocean greenery . tr6")],
    "Vastitas Borealis": [
        ("building", ". + ocean . . tr2 temperature milestone greenery award city . ocean . greenery city temperature . tr5"),
        ("space", ". + . temperature . ocean city venus milestone temperature . tr4 ocean . temperature . tr5 . tr6"),
        ("event", ". + . ocean greenery + floater + ocean tr3 award . tr5 temperature greenery + temperature2 . tr5"),
        ("science microbe", ". + . . city . greenery . tr2 milestone temperature ocean tr3 temperature tr4 + >animal temperature tr5"),
        ("power city", ". + . tr3 . city + milestone . city greenery + ocean . city greenery . temperature tr8"),
        ("earth jovian", ". city floater . temperature floater . + temperature award + city greenery tr4 greenery + . city tr7"),
        ("plant animal", ". . greenery . greenery . greenery + . ocean award temperature tr4 greenery greenery ocean greenery . tr8")],
    "Terra Cimmeria": [
        ("building", ". . ocean . >power . temperature milestone greenery award city . ocean >power greenery city temperature . tr5"),
        ("space", ". + . temperature . ocean city venus milestone temperature . tr4 ocean . temperature . tr5 . tr6"),
        ("event", ". + . ocean greenery + floater + ocean tr3 award . tr4 temperature greenery + temperature2 . tr5"),
        ("science city", ". + . city . city greenery >event milestone . city ocean tr3 temperature tr4 + . temperature tr7"),
        ("power", ". + . tr3 . temperature + award . temperature greenery + ocean . city greenery . temperature tr8"),
        ("earth jovian", ". city floater . temperature floater . + . award + city greenery tr4 greenery + . city tr7"),
        ("plant animal microbe", ". . . greenery . greenery greenery + . ocean milestone temperature tr4 greenery greenery ocean greenery . tr6")],
}
# Production du joueur attaquée -> piste qui recule.
TRACK_OF = {"steel": "building", "titanium": "space", "megacredits": "event", "energy": "power",
            "heat": "earth", "plants": "plant"}

BONUS = {  # clé : (nom, ce que fait la carte)
    "meteor": ("Pluie de météores", "vous perdez jusqu'à 5 plantes"),
    "invasive": ("Espèces invasives", "vous perdez 1 animal ou microbe, MarsBot gagne 5 M€"),
    "research": ("Recherche et développement", "MarsBot joue une carte projet de plus"),
    "achievement": ("Surperformance", "un jalon, sinon une récompense dès la génération 6, sinon 5 M€"),
    "construction": ("Construction accélérée", "une ville près d'au moins 2 forêts ou océans"),
    "lobbyists": ("Lobbyistes", "MarsBot pousse un paramètre proche d'un bonus, sinon le moins avancé"),
    "neural": ("Réseau neuronal local", "une tuile à l'écart, 1 PV par case voisine que vous n'occupez pas"),
    "competition": ("Concurrence", "pour 5 M€, MarsBot renforce la récompense la plus disputée"),
}


class Stock(dict):
    """Les ressources du robot : prendre n'importe laquelle lui retire des M€, et il ne gagne rien par ce biais."""
    def __setitem__(self, key, value):
        lost = self[key] - value
        if lost > 0:
            self.set(max(0, self[key] - lost))

    def set(self, money):
        for k in RES:
            super().__setitem__(k, money)


class Tracks(dict):
    """Ses productions : la position de la piste correspondante. Une baisse fait reculer la piste."""
    def __init__(self, bot):
        super().__init__(dict.fromkeys(RES, 0))
        self.bot = bot

    def __setitem__(self, key, value):
        for _ in range(self[key] - value):
            self.bot.regress(TRACK_OF[key])

    def sync(self):
        for k, tag in TRACK_OF.items():
            super().__setitem__(k, self.bot.position(tag))


class Bot(Player):
    bot = True

    def __init__(self, game, index, level):
        super().__init__(game, index, "MarsBot")
        self.level = level
        self.easy, self.hard = level == "easy", level in ("hard", "brutal")
        self.tracks = [{"tags": tags.split(), "layout": layout.split(), "pos": 0, "skip": set()}
                       for tags, layout in BOARDS[game.board["name"]]]
        assert all(len(t["layout"]) == SIZE + 1 for t in self.tracks)
        self.res, self.prod = Stock(self.res), Tracks(self)
        self.cards = []          # cartes projet révélées ; self.played ne reçoit que Law Suit
        self.deck = []           # paquet de la génération : cartes projet et clés de BONUS
        self.bonus = game.rng.sample(sorted(BONUS), len(BONUS))
        self.bonus_discard = []
        self.neural = None
        self.destroyed = 0       # cartes bonus retirées du jeu
        self.fresh = True        # premier tour de la génération
        self.said = (0, 0)       # lignes du journal écrites pendant son dernier tour

    # ------------------------------------------------------------- pistes
    def track(self, tag):
        return next((t for t in self.tracks if tag in t["tags"]), None)

    def position(self, tag):
        t = self.track(tag)
        return t["pos"] if t else 0

    def tags(self, tag, wild=False):
        return self.position(tag)

    def events(self):
        return self.position("event")

    @property
    def money(self):
        return self.res["megacredits"]

    def gain(self, n):
        self.res.set(self.money + n)

    def say(self, text, kind="info", card=None):
        self.game.note(f"MarsBot {text}", self, kind, card)

    def fail(self):
        n = 3 if self.easy else 5
        self.say(f"ne peut pas agir : +{n} M€")
        self.gain(n)

    def regress(self, tag):
        t = self.track(tag)
        if t["pos"]:
            t["skip"].add(t["pos"])
            t["pos"] -= 1
            self.prod.sync()

    def advance(self, t):
        if t["pos"] == SIZE:
            return self.fail()
        t["pos"] += 1
        self.prod.sync()
        if t["pos"] in t["skip"]:  # case déjà résolue avant un recul
            t["skip"].remove(t["pos"])
            return
        self.effect(t, t["layout"][t["pos"]])

    def effect(self, t, what):
        if what.startswith("tr"):
            self.say(f"gagne {what[2:]} NT", "tr")
            self.game.raise_tr(self, int(what[2:]))
        elif what.startswith(">"):
            self.advance(self.track(what[1:]))
        elif what == "+":
            if not self.easy:
                self.advance(t)
        elif what == "milestone":
            self.claim() or self.fail()
        elif what == "award":
            self.fund() or self.fail()
        elif what.startswith("temperature"):
            self.temperature(2 if what.endswith("2") else 1) or self.fail()
        elif what in ("ocean", "city", "greenery"):
            self.tile(what) or self.fail()

    def temperature(self, steps):
        if self.game.temperature >= 8:
            return False
        self.say("augmente la température", "heat")
        self.game.raise_global(self, "temperature", steps)
        return True

    # ------------------------------------------------------------- tuiles
    def near(self, cell, *tiles):
        return [n for n in self.game.neighbours(cell) if n["tile"] in tiles]

    def pick(self, options):
        """Départage au hasard, comme sur la table : le coût d'une carte révélée compte les options."""
        if len(options) == 1:
            return options[0]
        card = self.game.draw(1)
        if not card:
            return self.game.rng.choice(options)
        self.game.discard += card
        return options[(card[0].get("cost", 0) - 1) % len(options)]

    def icons(self, cell):
        g, sold = self.game, self.sold(cell)
        n = (2.5 if self.can_buy(sold) else 0) if sold else len(cell["bonus"])
        # Icônes en plus, selon l'aide de jeu du plateau et les objectifs de la partie
        n += (g.board["name"] == "Utopia Planitia" or self.aims("edge_tiles")) and g.on_edge(cell)
        n += (g.board["name"] == "Vastitas Borealis" or self.aims("volcanic_tiles")) and g.by_volcano(cell)
        return n + (self.aims("near_special") and any(map(g.is_special, g.neighbours(cell))))

    def aims(self, counter):
        return any(x["counter"] == counter for x in self.game.milestones + self.game.awards)

    @staticmethod
    def sold(cell):
        """Le bonus payant d'une case : océan (Hellas) ou température (Vastitas)."""
        return next((b for b in cell["bonus"] if b in CELL_PRICE), None)

    def can_buy(self, bonus):
        return self.game.stage != "final_greenery" and self.money >= CELL_PRICE[bonus] and self.game.sells(self, bonus)

    def best(self, cells, score=lambda c: 0):
        order = {"Hellas": ("ocean", "polar", "icons"), "Elysium": ("ocean", "icons", "south"),
                 "Terra Cimmeria": ("ocean", "special", "icons"), "Vastitas Borealis": ("icons", "edge", "ocean")}
        rules = {"ocean": lambda c: len(self.near(c, "ocean")), "icons": self.icons,
                 "polar": lambda c: c["row"] >= 7, "south": lambda c: c["row"] >= 5, "edge": self.game.on_edge,
                 "special": lambda c: any(map(self.game.is_special, self.game.neighbours(c)))}
        names = order.get(self.game.board["name"], ("ocean", "icons"))
        if self.aims("inland_tiles") and names.index("ocean") < names.index("icons"):  # Montagnard : l'océan après les icônes
            names = [n for n in names if n != "ocean"]
            names.insert(names.index("icons") + 1, "ocean")
        if not cells:
            return None
        ranks = [(score(c), *(rules[n](c) for n in names)) for c in cells]
        return self.pick([c for c, r in zip(cells, ranks) if r == max(ranks)])

    def tile(self, tile, only=lambda c: True):
        """Pose la tuile à la meilleure place. False si c'est impossible."""
        g = self.game
        if tile == "ocean" and g.oceans >= 9:
            return False

        def value(c):
            if tile == "city":
                return len(self.near(c, "greenery"))
            if tile == "greenery":
                towns = self.near(c, "city", "capital")
                return sum(n["owner"] == self.index for n in towns) - sum(n["owner"] == g.humans[0].index for n in towns)
            return 0
        cell = self.best([c for c in g.spaces_for(self, tile) if only(c)], value)
        if cell is None:
            return False
        g.put_tile(self, cell, tile)
        return True

    def cell_bonus(self, cell):
        """1 M€ par icône recouverte et 2 M€ par océan voisin."""
        sold = self.sold(cell)
        if not sold:
            self.gain(len(cell["bonus"]))
        self.gain(2 * len(self.near(cell, "ocean")))
        if sold and self.can_buy(sold):
            self.res.set(self.money - CELL_PRICE[sold])
            self.tile("ocean") if sold == "ocean" else self.temperature(1)

    # ------------------------------------------------------------- jalons et récompenses
    def meets(self, m):
        pos = [t["pos"] for t in self.tracks]
        projects = [c for c in self.cards if c["type"] != "event"]
        rules = {"hand": min(pos) >= 4, "tag:building": self.position("building") >= 8,
                 "distinct_tags": min(pos) >= 3, "with_requirements": self.money >= 35,
                 "production:energy": self.position("power") >= 6,
                 "tag:jovian": self.position("jovian") >= 6 if self.game.board["name"] == "Hellas"
                 else self.position("power") >= 5,
                 "all_productions": min(pos) >= 2, "best_production": max(pos) >= 10,
                 "bio_tags": self.position("plant") >= 4, "project_cards": len(projects) >= 15,
                 "events": len(self.cards) - len(projects) >= 5,
                 "special_tiles": self.destroyed >= 3, "colonies": False, "resource_kinds": False, "delegates": False,
                 "planet_tags": False,  # Vénus, Colonies et Turmoil n'existent pas contre MarsBot
                 "production:steel+titanium": self.position("building") + self.position("space") >= 7,
                 "tag:science": self.position("science") >= 4, "tag:plant": self.position("plant") >= 4,
                 "tag:space": self.position("space") >= 5, "tag:city": self.position("city") >= 6,
                 "tag:earth": self.position("earth") >= 5,
                 "production:energy+heat": self.position("power") + self.position("earth") >= 10,
                 "bio_resources": max(self.position("science"), self.position("plant")) >= 6
                 if self.game.board["name"] == "Vastitas Borealis" else self.position("plant") >= 7,
                 "production:plants": self.position("plant") >= 10,
                 "production:megacredits": self.position("event") >= (10 if self.game.board["name"] == "Terra Cimmeria" else 8),
                 "tile_kinds": self.game.cities(self.index) and self.game.greeneries(self.index) and self.position("building") >= 5,
                 "full_stock": min(pos) >= 3, "expensive_cards": sum(c.get("cost", 0) >= 20 for c in self.cards) >= 3}
        if m["counter"] in rules:
            return rules[m["counter"]]
        return self.game.measure_board(self, m["counter"]) >= m["min"]  # NT, villes, forêts, tuiles

    def claimable(self):
        g = self.game
        return [] if len(g.claimed) >= 3 else [
            i for i, m in enumerate(g.milestones) if i not in g.claimed and self.meets(m)]

    def claim(self):
        """Le jalon que le joueur est le plus près d'obtenir."""
        g, human = self.game, self.game.humans[0]
        found = self.claimable()
        if not found:
            return False
        i = min(found, key=lambda i: max(0, g.milestones[i]["min"] - g.measure(human, g.milestones[i]["counter"])))
        self.say(f"obtient le jalon {g.milestones[i]['name']}", "milestone")
        g.claimed[i] = self.index
        on_goal(g, self)
        return True

    def strength(self, counter):
        """Sa valeur dans une récompense."""
        at = self.position
        special = {"production:megacredits": at("building") + at("event"), "tag:science": at("science"),
                   "resource:heat": at("power") + 5, "resource:steel+titanium": at("space") + 5,
                   "green_cards": sum(c["type"] == "automated" for c in self.cards), "tag:space": at("space"),
                   "card_resources": self.money // 5, "tag:building": at("building"),
                   "expensive_cards": sum(c.get("cost", 0) >= 20 for c in self.cards),
                   "resource:steel+energy": at("power") + 5, "tr": max(0, self.tr - 15),
                   "production:plants": at("plant") - 2, "cheap_cards": sum(c.get("cost", 0) <= 10 for c in self.cards),
                   "tags:jovian+earth": max(at("jovian"), at("earth")) + 5,
                   "production:steel+titanium": max(at("building"), at("space")),
                   "production:steel+titanium+plants+energy+heat": 2 * max(t["pos"] for t in self.tracks),
                   "bio_resources": at("plant") + 5, "with_requirements": self.money // 7,
                   "all_kinds": sum(t["pos"] >= 3 for t in self.tracks), "played_cards": len(self.cards),
                   "production:steel+heat": at("building") + at("power")}
        value = special[counter] if counter in special else self.game.measure_board(self, counter)
        return value - 5 if self.easy else value

    def rival(self, counter):
        """La valeur du joueur telle que MarsBot l'estime avant de financer : ses productions comptent aussi."""
        p = self.game.humans[0]
        if counter == "resource:heat":
            return p.res["heat"] + p.res["energy"] + p.prod["heat"]
        if counter == "resource:steel+titanium":
            return sum(p.res[r] + p.prod[r] for r in ("steel", "titanium"))
        return self.game.measure(p, counter)

    def fund(self):
        g = self.game
        if len(g.funded) >= 3:
            return False
        lead = {i: self.strength(a["counter"]) - self.rival(a["counter"])
                for i, a in enumerate(g.awards) if i not in g.funded}
        i = max(lead, key=lead.get)
        if lead[i] <= 0:
            return False
        self.say(f"finance la récompense {g.awards[i]['name']}", "award")
        g.funded[i] = self.index
        on_goal(g, self)
        return True

    # ------------------------------------------------------------- cartes
    def deal(self):
        """Paquet de la génération : 3 cartes projet (4 en brutal, 3 de plus au départ avec les préludes) et 1 bonus."""
        n = 4 if self.level == "brutal" else 3
        if self.game.generation == 1 and self.game.prelude:
            n += 3
        bonus = self.draw_bonus()
        self.deck = self.game.draw(n) + ([bonus] if bonus else [])
        self.game.rng.shuffle(self.deck)
        self.fresh = True

    def draw_bonus(self):
        if not self.bonus:
            self.bonus, self.bonus_discard = self.bonus_discard, []
            self.game.rng.shuffle(self.bonus)
        return self.bonus.pop() if self.bonus else None

    def take_turn(self):
        start = len(self.game.log)
        if not self.deck:
            self.passed = True
            self.say("passe", "pass")
        else:
            if self.hard and self.fresh and self.money >= 8 \
                    and len(self.claimable()) >= 3 - len(self.game.claimed) > 0 and self.claim():
                self.res.set(self.money - 8)
            self.fresh = False
            card = self.deck.pop()
            self.bonus_card(card) if isinstance(card, str) else self.project(card)
        self.said = (start, len(self.game.log))

    def project(self, card):
        self.say(f"joue {card['name']}", "play", card["name"])
        self.cards.append(card)
        tags = card.get("tags", []) + (["event"] if card["type"] == "event" else [])
        if not tags:
            self.fail()
        for tag in tags:
            track = min(self.tracks, key=lambda t: t["pos"]) if tag == "wild" else self.track(tag)
            if track:
                self.advance(track)
        special().on_card_played(self.game, self, card)

    def draw_project(self, test=lambda c: True):
        """Révèle des cartes jusqu'à en trouver une qui convient, et la joue."""
        found, skipped = None, []
        while found is None:
            got = self.game.draw(1)
            if not got:
                break
            if test(got[0]):
                found = got[0]
            else:
                skipped.append(got[0])
        self.game.discard += skipped
        if found:
            self.project(found)
        return found is not None

    def bonus_card(self, key):
        self.say(f"révèle « {BONUS[key][0]} » : {BONUS[key][1]}", "bonus")
        if not getattr(self, "on_" + key)():  # True : la carte quitte la partie
            self.bonus_discard.append(key)
        else:
            self.destroyed += 1

    def on_meteor(self):
        p = self.game.humans[0]
        if p.has("Protected Habitats") or p.has("Asteroid Deflection System"):
            return True
        lost = min(5, p.res["plants"])
        if lost:
            p.res["plants"] -= lost
            self.game.attacked(self, p)
            self.game.plants_removed = True
            self.game.note(f"{p.name} perd {lost} plantes", p, "attack")
        return lost >= 3

    def on_invasive(self):
        self.infest()
        self.gain(5)

    def infest(self):
        """Retire au joueur l'animal ou le microbe qui rapporte le plus."""
        g, p = self.game, self.game.humans[0]

        def worth(c):
            v = c.get("victoryPoints")
            return v.get("each", 1) / v.get("per", 1) if isinstance(v, dict) and "resourcesHere" in v else 0
        cards = [c for q, c in g.removable(self, "Animal") + g.removable(self, "Microbe") if q is p]
        if not cards:
            return False
        card = self.pick([c for c in cards if worth(c) == max(map(worth, cards))])
        g.attacked(self, p)
        g.note(f"{p.name} perd 1 ressource sur {card['name']}", p, "attack")
        g.add_resource(p, card["name"], -1)
        return True

    def on_research(self):
        self.draw_project()

    def on_achievement(self):
        if self.claim() or self.game.generation >= 6 and self.fund():
            return True
        self.gain(5)

    def on_construction(self):
        return self.tile("city", lambda c: len(self.near(c, "greenery", "ocean")) >= 2)

    def on_neural(self):
        g = self.game
        cells = [c for c in g.spaces_for(self, "isolated") if len(list(g.neighbours(c))) == 6
                 and not any(n["kind"] == "ocean" or n.get("reserved") for n in g.neighbours(c))]
        cell = self.best(cells)
        if cell is None:
            self.draw_project()
            return False
        g.put_tile(self, cell, "special")
        cell["card"], self.neural = "Neural Instance", cell
        return True

    def on_lobbyists(self):
        g = self.game
        steps = min((v - g.temperature) // 2 for v in (-24, -20, 0, 8) if v > g.temperature) if g.temperature < 8 else 0
        if 1 <= steps <= 2:
            return self.temperature(2)
        steps = min(v - g.oxygen for v in (8, 14) if v > g.oxygen) if g.oxygen < 14 else 0
        if 1 <= steps <= 2 and self.tile("greenery"):
            g.raise_global(self, "oxygen", 1)
            return True
        if self.tile("ocean", lambda c: len(self.near(c, "ocean")) >= 2):
            return True
        left = {"oxygen": 14 - g.oxygen, "oceans": 9 - g.oceans, "temperature": (8 - g.temperature) // 2}
        for name in sorted(left, key=left.get, reverse=True):
            if not left[name]:
                break
            if name == "oceans":
                done = self.tile("ocean")
            elif name == "temperature":
                done = self.temperature(1)
            else:
                self.say("augmente l'oxygène", "greenery")
                g.raise_global(self, "oxygen", 1)
                done = True
            if done:
                break

    def on_competition(self):
        g, human = self.game, self.game.humans[0]
        if self.money >= 5:
            # La plus disputée : celle où le joueur mène de peu (ou égalise), sinon celle où MarsBot mène le moins.
            gap = {i: g.measure(human, g.awards[i]["counter"]) - self.strength(g.awards[i]["counter"]) for i in g.funded}
            for i in sorted(gap, key=lambda i: (gap[i] < 0, abs(gap[i]))):
                if self.support(g.awards[i]["counter"]):
                    self.res.set(max(0, self.money - 5))
                    return
        extra = self.draw_bonus()
        if extra:
            self.bonus_card(extra)

    def support(self, counter):
        """L'action qui renforce une récompense. False si elle est impossible."""
        g = self.game
        tag = {"tag:science": "science", "resource:heat": "power", "resource:steel+titanium": "space", "tag:space": "space",
               "tag:building": "building", "resource:steel+energy": "power", "tag:earth": "earth", "production:plants": "plant",
               "tag:power": "power", "bio_resources": "plant", "events": "event"}.get(counter)
        if counter == "production:megacredits":
            tag = min(("building", "event"), key=self.position)
        if tag:
            if self.position(tag) == SIZE:
                return False
            self.advance(self.track(tag))
            return True
        pair = {"production:steel+heat": ("building", "power", min), "tags:science+space": ("science", "space", min),
                "tags:jovian+earth": ("jovian", "earth", max), "production:steel+titanium": ("building", "space", max)}.get(counter)
        t = pair and pair[2]((self.track(pair[0]), self.track(pair[1])), key=lambda t: t["pos"])
        if counter in ("production:steel+titanium+plants+energy+heat", "all_kinds"):
            t = (max if counter.startswith("prod") else min)(self.tracks, key=lambda t: t["pos"])
        if t:
            if t["pos"] == SIZE:
                return False
            self.advance(t)
            return True
        if counter in ("cities", "towns"):
            return self.tile("city")
        if counter == "near_special":
            return self.tile("city", lambda c: any(map(g.is_special, g.neighbours(c))))
        if counter == "edge_tiles":
            return self.tile("greenery", g.on_edge)
        if counter == "inland_tiles":  # sur Vastitas, à l'écart aussi des cases réservées aux océans
            return self.tile("greenery", lambda c: not any(
                n["tile"] == "ocean" or n["kind"] == "ocean" and g.board["name"] == "Vastitas Borealis" for n in g.neighbours(c)))
        if counter == "cheap_cards":
            return self.draw_project(lambda c: c.get("cost", 0) <= 10)
        if counter == "played_cards":
            return self.draw_project(lambda c: True)
        if counter in ("tiles", "greeneries", "largest_group"):
            return self.tile("greenery")
        if counter == "south_tiles":
            return self.tile("greenery", lambda c: c["row"] >= 5)
        if counter == "shore_tiles":
            return self.tile("greenery", lambda c: self.near(c, "ocean"))
        if counter == "green_cards":
            return self.draw_project(lambda c: c["type"] == "automated")
        if counter == "expensive_cards":
            return self.draw_project(lambda c: c.get("cost", 0) >= 20)
        if counter == "card_resources":
            return self.infest()
        if counter == "tr":
            self.effect(None, "tr2")
            return True
        return False

    # ------------------------------------------------------------- fin de partie
    def final_greeneries(self):
        """Une forêt pour chaque piste dont la prochaine case est une forêt."""
        for t in self.tracks:
            nxt = t["pos"] + 1
            if nxt <= SIZE and nxt not in t["skip"] and t["layout"][nxt] == "greenery":
                if self.tile("greenery"):
                    t["pos"] = nxt
                    self.prod.sync()
                else:
                    self.fail()

    def rate(self):
        """M€ pour 1 PV : 8 au début, 1 à la dernière génération."""
        return max(1, min(8, self.game.last_generation + 1 - self.game.generation))

    def points(self):
        """Ce que lui seul marque."""
        g, neural = self.game, 0
        if self.neural:
            neural = sum(n["owner"] != g.humans[0].index for n in g.neighbours(self.neural))
        icons = 0
        if self.hard:  # 1 PV par carte révélée qui montre des points positifs
            icons = sum(isinstance(v, (dict, str)) or v >= 0
                        for v in (c.get("victoryPoints") for c in self.cards) if v is not None)
        return {"Réseau neuronal": neural, "M€": self.money // self.rate(), "Cartes": icons}

    def view(self):
        g = self.game
        start, end = self.said
        return {"level": LEVELS[self.level], "left": len(self.deck), "rate": self.rate(),
                "tracks": [{"tags": t["tags"], "layout": t["layout"], "pos": t["pos"], "skip": sorted(t["skip"])}
                           for t in self.tracks],
                "turn": [e["t"].removeprefix("MarsBot ") for e in g.log[start:end]], "cards": self.cards}


def special():
    import special as module
    return module

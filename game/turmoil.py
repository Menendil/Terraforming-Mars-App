"""Turmoil : partis, délégués, influence, événements mondiaux et cartes projet de l'extension.

Partis et événements suivent la règle de base : un seul bonus et une seule politique par parti.
"""
from extensions import fixed  # noqa: F401  (assure l'ordre de chargement avec special.py)
from special import ACTIONS, CAN_PLAY, PLAY, can, play, steal  # noqa: F401

NEUTRAL = -1
# Dans l'ordre du plateau, sens horaire.
PARTIES = {
    "Mars First": {"label": "Mars d'abord", "bonus": "+1 M€ par badge bâtiment",
                   "policy": "Poser une tuile sur Mars : +1 acier"},
    "Scientists": {"label": "Scientifiques", "bonus": "+1 M€ par badge science",
                   "policy": "Action, 1 fois par génération : 10 M€, piochez 3 cartes"},
    "Unity": {"label": "Unité", "bonus": "+1 M€ par badge Vénus, Terre et jovien",
              "policy": "Votre titane vaut 1 M€ de plus"},
    "Greens": {"label": "Verts", "bonus": "+1 M€ par badge plante, microbe et animal",
               "policy": "Poser une forêt : +4 M€"},
    "Reds": {"label": "Rouges", "bonus": "+1 NT au plus bas NT (ex æquo compris)",
             "policy": "Chaque NT gagné pendant votre tour coûte 3 M€"},
    "Kelvinists": {"label": "Kelvinistes", "bonus": "+1 M€ par production de chaleur",
                   "policy": "Action : 10 M€, production énergie +1 et chaleur +1"},
}
LABEL = {k: v["label"] for k, v in PARTIES.items()}


class Turmoil:
    def __init__(self, g, chance):
        self.g = g
        self.ruling = self.dominant = "Greens"
        self.chairman = NEUTRAL
        self.parties = {k: {"delegates": {}, "leader": None} for k in PARTIES}
        self.reserve = {p.index: 7 for p in g.players}
        self.reserve[NEUTRAL] = 13  # le quatorzième est président
        self.lobbied = set()        # qui a déjà envoyé son délégué gratuit cette génération
        self.researched = set()     # politique des Scientifiques déjà utilisée
        self.influence_bonus = {}
        names = [n for n, e in EVENTS.items()
                 if all({"venus": g.with_venus, "colonies": g.with_colonies}[x] for x in e.get("needs", ()))]
        self.chance = chance
        self.events, self.past = chance.sample(names, len(names)), []
        self.current = None
        self.coming = self.reveal()
        self.distant = self.reveal()

    # -------------------------------------------------------- délégués
    def size(self, party):
        return sum(self.parties[party]["delegates"].values())

    def send(self, who, party):
        if not self.reserve[who]:
            return
        self.reserve[who] -= 1
        d = self.parties[party]["delegates"]
        d[who] = d.get(who, 0) + 1
        self.check_leader(party, who)
        self.check_dominant()

    def remove(self, who, party):
        d = self.parties[party]["delegates"]
        d[who] -= 1
        if not d[who]:
            del d[who]
        self.reserve[who] += 1
        self.check_leader(party, who)
        self.check_dominant()

    def check_leader(self, party, who):
        """Le chef garde sa place tant que personne n'a plus de délégués que lui."""
        area = self.parties[party]
        before = area["leader"]
        self.elect(area, who)
        new = area["leader"]
        if new not in (before, None, NEUTRAL) and self.g.players[new].has("Corridors of Power"):
            self.g.players[new].hand += self.g.draw(1)

    def elect(self, area, who):
        d, n = area["delegates"], len(self.g.players)
        if not d:
            area["leader"] = None
            return
        if area["leader"] is None:
            area["leader"] = who
        most = max(d.values())
        if d.get(area["leader"], 0) != most:
            start = area["leader"] if area["leader"] != NEUTRAL else self.g.active
            order = [(start + i) % n for i in range(n)] + [NEUTRAL]
            area["leader"] = next(i for i in order if d.get(i, 0) == most)

    def check_dominant(self):
        if self.size(self.dominant) != max(map(self.size, PARTIES)):
            self.next_dominant(self.dominant)

    def next_dominant(self, start):
        """En cas d'égalité, le premier parti en partant du parti donné, dans le sens horaire."""
        names = list(PARTIES)
        i, most = names.index(start), max(map(self.size, PARTIES))
        for name in reversed(names[i + 1:] + names[:i]):
            if self.size(name) == most:
                self.dominant = name
                return

    def influence(self, p):
        area = self.parties[self.dominant]
        mine, leads = area["delegates"].get(p.index, 0), area["leader"] == p.index
        return ((self.chairman == p.index) + leads + (mine > (1 if leads else 0))
                + self.influence_bonus.get(p.index, 0))

    def supports(self, p, party):
        return self.ruling == party or self.parties[party]["delegates"].get(p.index, 0) >= 2

    def leaders(self, p):
        return sum(a["leader"] == p.index for a in self.parties.values())

    def points(self, p):
        return self.leaders(p) + (self.chairman == p.index)

    # ---------------------------------------------------- actions du joueur
    def lobby_cost(self, p):
        return 5 if p.index in self.lobbied else 0

    def actions(self, p):
        out = []
        if self.reserve[p.index] and self.g.money(p) >= self.lobby_cost(p):
            out += [{"type": "delegate", "party": k} for k in PARTIES]
        if self.g.money(p) >= 10 and (self.ruling == "Kelvinists"
                                      or self.ruling == "Scientists" and p.index not in self.researched):
            out.append({"type": "policy"})
        return out

    def lobby(self, p, party):
        g, cost = self.g, self.lobby_cost(p)
        g.note(f"{p.name} envoie un délégué : {LABEL[party]}", p, "turmoil")
        g.pay(p, cost)
        self.lobbied.add(p.index)
        self.send(p.index, party)

    def use_policy(self, p):
        g = self.g
        g.note(f"{p.name} utilise la politique : {LABEL[self.ruling]}", p, "turmoil")
        g.pay(p, 10)
        if self.ruling == "Scientists":
            self.researched.add(p.index)
            p.hand += g.draw(3)
        else:
            p.prod["energy"] += 1
            p.prod["heat"] += 1

    def send_many(self, p, count, many=False):
        """Place des délégués de la réserve : tous dans un parti, ou un par un (many)."""
        count = min(count, self.reserve[p.index])
        if count <= 0:
            return

        def go(party, n):
            for _ in range(n):
                self.send(p.index, party)
            self.g.note(f"{p.name} place {n} délégué(s) : {LABEL[party]}", p, "turmoil")
        for _ in range(count if many else 1):
            n = 1 if many else count
            self.g.later(self.g.choose, p, f"Dans quel parti placer {n} délégué(s) ?",
                         [(self.describe(k), lambda k=k: go(k, n)) for k in PARTIES], False)

    def describe(self, party):
        area = self.parties[party]
        names = [f"{'neutre' if i == NEUTRAL else self.g.players[i].name} {n}" for i, n in area["delegates"].items()]
        return LABEL[party] + (f" ({', '.join(names)})" if names else " (vide)")

    # ------------------------------------------------- phase de fin de génération
    def phase(self):
        g = self.g
        g.note("Turmoil : chaque joueur perd 1 NT", kind="turmoil")
        for p in g.players:
            p.tr = max(0, p.tr - 1)
        if self.current:
            e = EVENTS[self.current]
            g.note(f"Événement mondial : {e['label']}", kind="turmoil")
            order = [g.players[(g.first + i) % len(g.players)] for i in range(len(g.players))]
            e["run"](g, order)
        g.later(self.new_government)

    def new_government(self):
        g = self.g
        self.ruling = self.dominant
        area = self.parties[self.ruling]
        leader = NEUTRAL if area["leader"] is None else area["leader"]
        for who, n in area["delegates"].items():
            self.reserve[who] += n - (who == leader)
        area.update(delegates={}, leader=None)
        self.reserve[self.chairman] += 1
        self.chairman = leader
        chief = "un délégué neutre" if leader == NEUTRAL else g.players[leader].name
        g.note(f"{LABEL[self.ruling]} au pouvoir, président : {chief}", kind="turmoil")
        if leader != NEUTRAL:
            g.raise_tr(g.players[leader], 1)
        self.ruling_bonus()
        self.next_dominant(self.ruling)
        self.lobbied.clear()
        self.researched.clear()
        if self.current:
            self.past.append(self.current)
        self.current = self.coming
        self.send(NEUTRAL, EVENTS[self.current]["now"])
        self.coming = self.distant
        self.distant = self.reveal()

    def reveal(self):
        if not self.events:
            self.events, self.past = self.chance.sample(self.past, len(self.past)), []
        name = self.events.pop()
        self.send(NEUTRAL, EVENTS[name]["revealed"])
        return name

    def ruling_bonus(self):
        g = self.g
        if self.ruling == "Reds":
            lowest = min(p.tr for p in g.players)
            for p in [p for p in g.players if p.tr == lowest and (not g.solo or p.tr <= 20)]:
                g.raise_tr(p, 1)
            return
        tags = {"Mars First": ("building",), "Scientists": ("science",), "Unity": ("venus", "earth", "jovian"),
                "Greens": ("plant", "microbe", "animal"), "Kelvinists": ()}[self.ruling]
        for p in g.players:
            p.res["megacredits"] += p.prod["heat"] if self.ruling == "Kelvinists" else sum(p.tags(t) for t in tags)

    def view(self):
        def event(name):
            return name and {"name": EVENTS[name]["label"], "text": EVENTS[name]["text"],
                             "now": LABEL[EVENTS[name]["now"]]}
        return {"ruling": self.ruling, "dominant": self.dominant, "chairman": self.chairman,
                "parties": [dict(PARTIES[k], key=k, leader=a["leader"], delegates=list(a["delegates"].items()))
                            for k, a in self.parties.items()],
                "current": event(self.current), "coming": event(self.coming), "distant": event(self.distant),
                "influence": [self.influence(p) for p in self.g.players],
                "reserve": [self.reserve[p.index] for p in self.g.players],
                "cost": [self.lobby_cost(p) for p in self.g.players]}


# ------------------------------------------------------- événements mondiaux
EVENTS = {}


def event(name, label, text, revealed, now, needs=()):
    def add(fn):
        EVENTS[name] = {"label": label, "text": text, "revealed": revealed, "now": now, "needs": needs, "run": fn}
        return fn
    return add


def each(fn):
    """fn(g, p, influence) pour chaque joueur, dans l'ordre du tour."""
    def run(g, order):
        for p in order:
            fn(g, p, g.turmoil.influence(p))
    return run


def gain(res, count, value=1, most=5):
    return each(lambda g, p, inf: p.res.update({res: p.res[res] + value * (min(most, count(g, p)) + inf)}))


def lose(res, count, value):
    return each(lambda g, p, inf: p.res.update(
        {res: max(0, p.res[res] - value * max(0, min(5, count(g, p)) - inf))}))


def tag(name):
    return lambda g, p: p.tags(name)


def cities(g, p):
    return g.cities(p.index)


def without_reward(g, fn, *args):
    """Comme le gouvernement mondial : ni NT ni bonus."""
    g.government = True
    fn(*args)
    g.later(g.end_government)


for _name, _label, _text, _revealed, _now, _run, _needs in (
    ("Asteroid Mining", "Extraction d'astéroïdes", "+1 titane par badge jovien (5 au plus) et par influence.",
     "Reds", "Unity", gain("titanium", tag("jovian")), ()),
    ("Celebrity Leaders", "Dirigeants célèbres", "+2 M€ par événement joué (5 au plus) et par influence.",
     "Unity", "Greens", gain("megacredits", lambda g, p: p.events(), 2), ()),
    ("Generous Funding", "Financement généreux", "+2 M€ par tranche de 5 NT au-dessus de 15 (5 au plus) et par influence.",
     "Kelvinists", "Unity", gain("megacredits", lambda g, p: max(0, (p.tr - 15) // 5), 2), ()),
    ("Homeworld Support", "Soutien de la Terre", "+2 M€ par badge Terre (5 au plus) et par influence.",
     "Reds", "Unity", gain("megacredits", tag("earth"), 2), ()),
    ("Interplanetary Trade", "Commerce interplanétaire", "+2 M€ par badge espace (5 au plus) et par influence.",
     "Unity", "Unity", gain("megacredits", tag("space"), 2), ()),
    ("Productivity", "Productivité", "+1 acier par production d'acier (5 au plus) et par influence.",
     "Scientists", "Mars First", gain("steel", lambda g, p: p.prod["steel"]), ()),
    ("Scientific Community", "Communauté scientifique", "+1 M€ par carte en main (sans limite) et par influence.",
     "Reds", "Scientists", gain("megacredits", lambda g, p: len(p.hand), 1, 999), ()),
    ("Spin-Off Products", "Produits dérivés", "+2 M€ par badge science (5 au plus) et par influence.",
     "Greens", "Scientists", gain("megacredits", tag("science"), 2), ()),
    ("Strong Society", "Société solide", "+2 M€ par ville (5 au plus) et par influence.",
     "Reds", "Mars First", gain("megacredits", cities, 2), ()),
    ("Successful Organisms", "Organismes prospères", "+1 plante par production de plantes (5 au plus) et par influence.",
     "Mars First", "Scientists", gain("plants", lambda g, p: p.prod["plants"]), ()),
    ("Venus Infrastructure", "Infrastructures vénusiennes", "+2 M€ par badge Vénus (5 au plus) et par influence.",
     "Mars First", "Unity", gain("megacredits", tag("venus"), 2), ("venus",)),
    ("Microgravity Health Problems", "Maux de microgravité",
     "-3 M€ par colonie (5 au plus, moins votre influence).", "Mars First", "Scientists",
     lose("megacredits", lambda g, p: g.colony_count(p.index), 3), ("colonies",)),
    ("Miners On Strike", "Grève des mineurs", "-1 titane par badge jovien (5 au plus, moins votre influence).",
     "Mars First", "Greens", lose("titanium", tag("jovian"), 1), ()),
    ("Mud Slides", "Coulées de boue", "-4 M€ par tuile à vous à côté d'un océan (5 au plus, moins votre influence).",
     "Kelvinists", "Greens", lose("megacredits", lambda g, p: sum(
         c["owner"] == p.index and bool(c["tile"]) and any(n["tile"] == "ocean" for n in g.neighbours(c))
         for c in g.cells.values()), 4), ()),
    ("Pandemic", "Pandémie", "-3 M€ par badge bâtiment (5 au plus, moins votre influence).",
     "Greens", "Mars First", lose("megacredits", tag("building"), 3), ()),
    ("Riots", "Émeutes", "-4 M€ par ville (5 au plus, moins votre influence).",
     "Mars First", "Reds", lose("megacredits", cities, 4), ()),
    ("Solar Flare", "Éruption solaire", "-3 M€ par badge espace (5 au plus, moins votre influence).",
     "Unity", "Kelvinists", lose("megacredits", tag("space"), 3), ()),
    ("Solarnet Shutdown", "Panne de Solarnet", "-3 M€ par carte bleue (5 au plus, moins votre influence).",
     "Scientists", "Mars First",
     lose("megacredits", lambda g, p: sum(c["type"] == "active" for c in p.played), 3), ()),
):
    event(_name, _label, _text, _revealed, _now, _needs)(_run)


@event("Aquifer Released By Public Council", "Aquifère libéré", "Le premier joueur pose un océan. +1 plante et +1 acier par influence.",
       "Mars First", "Greens")
def aquifer(g, order):
    without_reward(g, g.later, g.place_ocean, order[0])
    for p in order:
        p.res["plants"] += g.turmoil.influence(p)
        p.res["steel"] += g.turmoil.influence(p)


@event("Cloud Societies", "Sociétés des nuages", "+1 flotteur sur chaque carte à flotteurs, puis +1 par influence sur une carte.",
       "Unity", "Reds", ("venus", "colonies"))
@each
def clouds(g, p, inf):
    for c in g.holders(p, "Floater"):
        g.add_resource(p, c["name"], 1)
    g.later(g.add_to_any, p, {"type": "Floater", "count": inf})


@event("Corrosive Rain", "Pluie corrosive", "Perdez 2 flotteurs d'une carte ou 10 M€. Piochez 1 carte par influence.",
       "Kelvinists", "Greens", ("venus", "colonies"))
@each
def rain(g, p, inf):
    p.hand += g.draw(inf)
    lost = min(10, p.res["megacredits"])
    g.later(g.choose, p, "Pluie corrosive : que perdre ?",
            [(f"{lost} M€", lambda: p.res.update(megacredits=p.res["megacredits"] - lost))]
            + [(f"2 flotteurs de {c['name']}", lambda c=c: g.add_resource(p, c["name"], -2), c, p)
               for c in g.holders(p, "Floater", 2)])


@event("Diversity", "Diversité", "+10 M€ avec 9 badges différents ou plus. L'influence compte comme des badges.",
       "Scientists", "Scientists")
@each
def diversity(g, p, inf):
    found = {t for c in p.played if c["type"] != "event" for t in c.get("tags", [])} - {"wild"}
    if len(found) + inf >= 9:
        p.res["megacredits"] += 10


@event("Dry Deserts", "Déserts arides", "Le premier joueur retire un océan. +1 ressource standard au choix par influence.",
       "Reds", "Unity")
def deserts(g, order):
    from engine import FR, RES
    if g.oceans and g.steps_left("oceans"):
        def dry(sel):
            g.cells[sel[0]["space"]].update(tile=None, owner=None)
            g.oceans -= 1
        g.ask(order[0], "Déserts arides : retirez un océan",
              [{"space": c["id"]} for c in g.cells.values() if c["tile"] == "ocean"], dry, kind="space")
    for p in order:
        for _ in range(g.turmoil.influence(p)):
            g.later(g.choose, p, "Déserts arides : gagnez 1 ressource",
                    [(FR[r].capitalize(), lambda r=r, p=p: p.res.update({r: p.res[r] + 1})) for r in RES])


@event("Eco Sabotage", "Éco-sabotage", "Perdez vos plantes, sauf 3 + votre influence.", "Greens", "Reds")
@each
def eco(g, p, inf):
    p.res["plants"] = min(p.res["plants"], 3 + inf)


def podium(g, scores):
    """[premiers ex æquo], [deuxièmes ex æquo] ; pas de deuxième si la première place est partagée."""
    ranks = sorted(set(scores.values()), reverse=True)
    groups = [[p for p in g.players if scores[p.index] == r] for r in ranks]
    return groups[0], groups[1] if len(groups) > 1 and len(groups[0]) == 1 else []


@event("Election", "Élections", "Influence + badges bâtiment + villes : le premier gagne 2 NT, le deuxième 1 NT.",
       "Greens", "Mars First")
def election(g, order):
    scores = {p.index: g.turmoil.influence(p) + p.tags("building") + g.cities(p.index) for p in order}
    if g.solo:
        g.raise_tr(order[0], 2 if scores[0] >= 10 else 1 if scores[0] >= 5 else 0)
        return
    first, second = podium(g, scores)
    for p in first:
        g.raise_tr(p, 2)
    for p in second:
        g.raise_tr(p, 1)


@event("Revolution", "Révolution", "Badges Terre + influence : le premier perd 2 NT, le deuxième 1 NT (avec au moins 1).",
       "Unity", "Mars First")
def revolution(g, order):
    scores = {p.index: g.turmoil.influence(p) + p.tags("earth") for p in order}
    first, second = ([order[0]] if scores[0] >= 4 else [], []) if g.solo else podium(g, scores)
    for group, n in ((first, 2), (second, 1)):
        for p in group:
            if scores[p.index]:
                p.tr = max(0, p.tr - n)


@event("Global Dust Storm", "Tempête de poussière",
       "Perdez toute votre chaleur. -2 M€ par badge bâtiment (5 au plus, moins votre influence).", "Kelvinists", "Greens")
@each
def dust(g, p, inf):
    p.res["heat"] = 0
    p.res["megacredits"] = max(0, p.res["megacredits"] - 2 * max(0, min(5, p.tags("building")) - inf))


@event("Improved Energy Templates", "Énergie améliorée",
       "Production d'énergie +1 par 2 badges énergie. L'influence compte comme des badges.", "Scientists", "Kelvinists")
@each
def energy(g, p, inf):
    p.prod["energy"] += p.tags("power", wild=True) // 2 if not inf else (p.tags("power", wild=True) + inf) // 2


@event("Jovian Tax Rights", "Droits de taxe joviens", "Production M€ +1 par colonie à vous. +1 titane par influence.",
       "Scientists", "Unity", ("colonies",))
@each
def jovian_tax(g, p, inf):
    p.prod["megacredits"] += g.colony_count(p.index)
    p.res["titanium"] += inf


@event("Paradigm Breakdown", "Rupture de paradigme", "Défaussez 2 cartes. +2 M€ par influence.", "Kelvinists", "Reds")
@each
def paradigm(g, p, inf):
    p.res["megacredits"] += 2 * inf
    if p.hand:
        g.discard_cards(p, 2)


@event("Red Influence", "Influence rouge",
       "-3 M€ par tranche de 5 NT au-dessus de 10 (5 au plus). Production M€ +1 par influence.", "Kelvinists", "Reds")
@each
def red_influence(g, p, inf):
    p.res["megacredits"] = max(0, p.res["megacredits"] - 3 * min(5, max(0, (p.tr - 10) // 5)))
    p.prod["megacredits"] += inf


@event("Sabotage", "Sabotage", "Production d'acier -1 et d'énergie -1. +1 acier par influence.", "Unity", "Reds")
@each
def sabotage(g, p, inf):
    for r in ("steel", "energy"):
        p.prod[r] = max(0, p.prod[r] - 1)
    p.res["steel"] += inf


@event("Snow Cover", "Manteau neigeux", "Température -4 °C. Piochez 1 carte par influence.", "Kelvinists", "Kelvinists")
def snow(g, order):
    if g.steps_left("temperature"):
        g.temperature = max(-30, g.temperature - 4)
    for p in order:
        p.hand += g.draw(g.turmoil.influence(p))


@event("Sponsored Projects", "Projets sponsorisés",
       "+1 ressource sur chaque carte qui en a déjà. Piochez 1 carte par influence.", "Scientists", "Greens")
@each
def sponsored(g, p, inf):
    for c in g.holders(p, None, 1, any_type=True):
        g.add_resource(p, c["name"], 1)
    p.hand += g.draw(inf)


@event("Volcanic Eruptions", "Éruptions volcaniques", "Température +4 °C. Production de chaleur +1 par influence.",
       "Scientists", "Kelvinists")
def volcano(g, order):
    without_reward(g, g.raise_global, order[0], "temperature", 2)
    for p in order:
        p.prod["heat"] += g.turmoil.influence(p)


@event("War On Earth", "Guerre sur Terre", "-4 NT. Chaque influence en évite 1.", "Mars First", "Kelvinists")
@each
def war(g, p, inf):
    p.tr = max(0, p.tr - max(0, 4 - inf))


# ------------------------------------------------------------ cartes projet
def spare_delegates(g):
    """(parti, à qui) pour chaque délégué qui n'est pas chef."""
    return [(k, who) for k, a in g.turmoil.parties.items() for who, n in a["delegates"].items()
            if n > (who == a["leader"])]


def whose(g, who):
    return "neutre" if who == NEUTRAL else g.players[who].name


@play("Banned Delegate")
def banned(g, p, card):
    g.choose(p, "Retirer quel délégué ?", [(f"{LABEL[k]} : {whose(g, who)}", lambda k=k, who=who: g.turmoil.remove(who, k))
                                           for k, who in spare_delegates(g)])


@can("Cultural Metropolis")
def can_metropolis(g, p, card):
    return g.turmoil.reserve[p.index] >= 2


@play("Cultural Metropolis")
def metropolis(g, p, card):
    g.turmoil.send_many(p, 2)


@can("Recruitment")
def can_recruit(g, p, card):
    return g.turmoil.reserve[p.index] > 0 and any(who == NEUTRAL for _, who in spare_delegates(g))


@play("Recruitment")
def recruit(g, p, card):
    def swap(k):
        g.turmoil.remove(NEUTRAL, k)
        g.turmoil.send(p.index, k)
    g.choose(p, "Remplacer un délégué neutre dans quel parti ?",
             [(g.turmoil.describe(k), lambda k=k: swap(k)) for k, who in spare_delegates(g) if who == NEUTRAL])


PLAY["Red Tourism Wave"] = PLAY["Hermetic Order of Mars"]


@can("Vote Of No Confidence")
def can_vote(g, p, card):
    return g.turmoil.chairman == NEUTRAL and g.turmoil.reserve[p.index] > 0 and g.can_afford_tr(p, 1, card["cost"])


@play("Vote Of No Confidence")
def vote(g, p, card):
    t = g.turmoil
    t.reserve[NEUTRAL] += 1
    t.reserve[p.index] -= 1
    t.chairman = p.index
    g.raise_tr(p, 1)


# Prélude 2
@can("Red Appeasement")
def can_appease(g, p, card):
    return not any(q.passed for q in g.players if q is not p)


@play("Red Appeasement")
def appease(g, p, card):
    p.passed, p.actions_done = True, 2
    if g.solo:
        g.stage = "production"


def permit_targets(g, p):
    return [q for q in g.players if q is not p and q.res["plants"]]


@can("Special Permit")
def can_permit(g, p, card):
    return g.solo or bool(permit_targets(g, p))


@play("Special Permit")
def permit(g, p, card):
    if g.solo:
        p.res["plants"] += 4
        return
    g.choose(p, "Voler 4 plantes à qui ?", [(f"{q.name} : {min(4, q.res['plants'])} plantes",
                                             lambda q=q: steal(g, p, q, "plants", 4, True)) for q in permit_targets(g, p)])


@can("Frontier Town")
def can_town(g, p, card):
    return p.prod["energy"] > 0 and bool(g.spaces_for(p, "city"))


@play("Frontier Town")
def town(g, p, card):
    p.prod["energy"] -= 1

    def after(cell):
        cell["card"] = card["name"]
        for _ in range(2):
            g.cell_bonus(p, cell, seaside=False)
    g.place(p, "city", g.spaces_for(p, "city"), "Posez une ville : son bonus compte 3 fois", after)


@can("WG Project")
def can_wg(g, p, card):
    return len(g.prelude_deck) >= 3


@play("WG Project")
def wg(g, p, card):
    drawn = [g.prelude_deck.pop() for _ in range(3)]
    g.ask(p, "Jouez 1 de ces préludes", [{"card": c} for c in drawn],
          lambda sel: g.play_prelude(p, sel[0]["card"]), kind="cards")

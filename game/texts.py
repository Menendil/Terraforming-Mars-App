"""Texte français des cartes, généré à partir du JSON (marche aussi pour les cartes custom)."""
from engine import FR, LIMITS

TYPES = {"animal": "animaux", "microbe": "microbes", "science": "science", "fighter": "chasseurs"}
TAGS = {"building": "bâtiment", "space": "espace", "science": "science", "power": "énergie",
        "earth": "Terre", "jovian": "jovien", "plant": "plante", "microbe": "microbe",
        "animal": "animal", "city": "ville", "wild": "joker"}


def amount(v):
    if isinstance(v, int):
        return str(v)
    per = f" par {v['per']}" if v.get("per", 1) > 1 else " par"
    if "tag" in v:
        who = " adverse" if v.get("others") else ""
        return f"1{per} badge {TAGS[v['tag']]}{who}"
    if "cities" in v:
        return f"1{per} ville" + (" sur Mars" if v["cities"].get("where") == "onmars" else "")
    return "1 par événement joué (tous les joueurs)"


def behavior_text(b):
    if "or" in b:
        return " OU ".join(behavior_text(x) for x in b["or"]["behaviors"])
    out = []
    for res, v in b.get("production", {}).items():
        sign = "-" if isinstance(v, int) and v < 0 else "+"
        out.append(f"Production {FR[res]} {sign}{amount(v).lstrip('-')}")
    for res, v in b.get("stock", {}).items():
        out.append(f"Gagnez {amount(v)} {FR[res]}")
    for name, n in b.get("global", {}).items():
        out.append({"temperature": f"Température +{2 * n} °C", "oxygen": f"Oxygène +{n} %"}[name])
    if b.get("tr"):
        out.append(f"NT +{b['tr']}")
    if "ocean" in b:
        out.append(f"Posez {b['ocean'].get('count', 1)} océan(s)"
                   + (" sur la terre" if b["ocean"].get("on") == "land" else ""))
    if "greenery" in b:
        out.append("Posez une forêt" + (" sur une case océan" if b["greenery"].get("on") == "ocean" else ""))
    if "city" in b:
        out.append("Posez une ville hors de Mars" if "space" in b["city"] else
                   "Posez une ville" + (" isolée" if b["city"].get("on") == "isolated" else ""))
    if "tile" in b:
        out.append("Posez une tuile spéciale")
    if "drawCard" in b:
        d = b["drawCard"]
        if isinstance(d, int):
            out.append(f"Piochez {d} carte(s)")
        elif d.get("pay"):
            out.append("Piochez 1 carte : achetez-la (3 M€) ou défaussez-la")
        elif "keep" in d:
            out.append(f"Piochez {d['count']}, gardez-en {d['keep']}")
        else:
            tag = f" à badge {TAGS[d['tag']]}" if "tag" in d else ""
            out.append(f"Piochez {d.get('count', 1)} carte(s){tag}")
    d = b.get("decreaseAnyProduction")
    if d:
        out.append(f"Un joueur perd {d['count']} production de {FR[d['type']]}")
    if b.get("removeAnyPlants"):
        out.append(f"Retirez jusqu'à {b['removeAnyPlants']} plantes à un joueur")
    if b.get("addResources"):
        out.append(f"+{b['addResources']} ressource sur cette carte")
    add = b.get("addResourcesToAnyCard")
    for a in add if isinstance(add, list) else [add] if add else []:
        out.append(f"+{a.get('count', 1)} {TYPES.get(str(a.get('type', '')).lower(), 'ressource')} sur une carte")
    if b.get("steelValue"):
        out.append("L'acier vaut 1 M€ de plus")
    if b.get("titaniumValue"):
        out.append("Le titane vaut 1 M€ de plus")
    if b.get("greeneryDiscount"):
        out.append(f"Une forêt coûte {8 - b['greeneryDiscount']} plantes")
    return ". ".join(out)


def action_text(card):
    a = card["action"]

    def one(a):
        if "or" in a:
            return " OU ".join(one(x) for x in a["or"]["behaviors"])
        spend = " + ".join(f"{n} {'ressource(s) d’ici' if r == 'resourcesHere' else FR[r]}"
                           for r, n in a.get("spend", {}).items() if r in FR or r == "resourcesHere")
        rest = {k: v for k, v in a.items() if k not in ("spend", "removeResourcesFromAnyCard", "title")}
        r = a.get("removeResourcesFromAnyCard")
        if r:
            spend = f"retirez 1 {TYPES[r['type'].lower()]} d'une carte"
        return (f"{spend} → " if spend else "") + behavior_text(rest)
    return "Action : " + one(a)


def requirement_text(card):
    out = []
    for r in card.get("requirements", []):
        word = "max" if r.get("max") else "min"
        if "temperature" in r:
            out.append(f"{word} {r['temperature']} °C")
        elif "oxygen" in r:
            out.append(f"{word} {r['oxygen']} % O₂")
        elif "oceans" in r:
            out.append(f"{word} {r['oceans']} océans")
        elif "tag" in r:
            out.append(f"{r.get('count', 1)} badge(s) {TAGS[r['tag']]}")
        elif "production" in r:
            out.append(f"production de {FR[r['production']]}")
        elif "greeneries" in r:
            out.append(f"{r['greeneries']} forêt à vous")
        elif "cities" in r:
            out.append(f"{r['cities']} villes en jeu")
    return ", ".join(out)


def points_text(card):
    v = card.get("victoryPoints")
    if v is None:
        return ""
    if isinstance(v, int):
        return f"{v} PV"
    if v == "special":
        return "3 PV si vie trouvée"
    if "resourcesHere" in v:
        if v.get("per"):
            return f"1 PV / {v['per']} ressources"
        return f"{v.get('each', 1)} PV / ressource"
    if "tag" in v:
        return f"1 PV / badge {TAGS[v['tag']]}"
    if "nextToThis" in v:
        return "1 PV / océan voisin" if "oceans" in v else "1 PV / ville voisine"
    return f"1 PV / {v.get('per', 1)} villes"


# Effets des cartes qui ont des règles en Python (special.py ou engine.py)
SPECIAL = {
    "Adaptation Technology": "Effet : vos prérequis globaux ont 2 crans de marge.",
    "Inventrix": "Première action : piochez 3 cartes. Effet : 2 crans de marge sur les prérequis globaux.",
    "Special Design": "La prochaine carte a 2 crans de marge sur les prérequis globaux.",
    "Arctic Algae": "Effet : +2 plantes à chaque océan posé.",
    "Herbivores": "Effet : +1 animal ici quand vous posez une forêt.",
    "Immigrant City": "Production énergie -1, M€ -2. Posez une ville. Effet : production M€ +1 par ville posée.",
    "Pets": "Effet : +1 animal ici à chaque ville. Les animaux ne peuvent pas être retirés.",
    "Rover Construction": "Effet : +2 M€ à chaque ville posée.",
    "Decomposers": "Effet : +1 microbe ici par badge animal, plante ou microbe joué.",
    "Ecological Zone": "Tuile à côté d'une forêt. Effet : +1 animal ici par badge animal ou plante joué.",
    "Industrial Center": "Tuile à côté d'une ville.",
    "Optimal Aerobraking": "Effet : événement espace → +3 M€ et +3 chaleur.",
    "Media Group": "Effet : +3 M€ après chaque événement.",
    "Mars University": "Effet : par badge science, défaussez une carte pour en piocher une.",
    "Olympus Conference": "Effet : par badge science, +1 science ici ou retirez-en 1 pour piocher.",
    "Viral Enhancers": "Effet : par badge plante, animal ou microbe, +1 plante ou +1 ressource sur la carte.",
    "Standard Technology": "Effet : +3 M€ après un projet standard.",
    "Protected Habitats": "Effet : vos plantes, animaux et microbes sont protégés.",
    "Research Coordination": "Le badge joker remplace un badge pour les prérequis.",
    "Extreme-Cold Fungus": "Action : +1 plante OU +2 microbes sur une carte.",
    "Search For Life": "Action : 1 M€, révélez une carte. Badge microbe = vie trouvée.",
    "Power Infrastructure": "Action : convertissez de l'énergie en M€.",
    "Robotic Workforce": "Copiez la production d'une de vos cartes bâtiment.",
    "Indentured Workers": "Votre prochaine carte coûte 8 M€ de moins.",
    "Land Claim": "Réservez une case pour vous.",
    "Flooding": "Posez un océan. Un voisin peut perdre 4 M€.",
    "Insulation": "Convertissez de la production de chaleur en production de M€.",
    "Large Convoy": "+5 plantes OU +4 animaux.",
    "Imported Hydrogen": "+3 plantes OU +3 microbes OU +2 animaux.",
    "Local Heat Trapping": "Dépensez 5 chaleur : +4 plantes OU +2 animaux.",
    "Moss": "Dépensez 1 plante.", "Nitrophilic Moss": "Dépensez 2 plantes.",
    "Nitrogen-Rich Asteroid": "Production plantes +1 (ou +4 avec 3 badges plante).",
    "Mining Rights": "Tuile sur un bonus acier ou titane : production +1.",
    "Mining Area": "Tuile sur un bonus acier/titane à côté d'une des vôtres : production +1.",
    "Urbanized Area": "Production énergie -1. Ville à côté de 2 villes.",
    "Noctis City": "Production énergie -1. Ville sur Noctis.",
    "Lava Tube Settlement": "Ville sur une case volcanique.",
    "Terraforming Ganymede": "NT +1, plus 1 par badge jovien.",
    "Asteroid Mining Consortium": "Prenez 1 production de titane à un joueur.",
    "Great Escarpment Consortium": "Prenez 1 production d'acier à un joueur.",
    "Energy Tapping": "Prenez 1 production d'énergie à un joueur.",
    "Power Supply Consortium": "Prenez 1 production d'énergie à un joueur.",
    "Hackers": "Un joueur perd 2 production de M€.",
    "Hired Raiders": "Volez 2 acier ou 3 M€.",
    "Sabotage": "Retirez 3 titane, 4 acier ou 7 M€ à un joueur.",
    "Virus": "Retirez 2 animaux ou 5 plantes à un joueur.",
    "Eccentric Sponsor": "Jouez une carte avec 25 M€ de remise.",
    "Ecology Experts": "Jouez une carte sans tenir compte des prérequis globaux.",
    "CrediCor": "Effet : +4 M€ après une carte ou un projet standard à 20 M€ ou plus.",
    "Helion": "Effet : la chaleur sert de M€.",
    "Interplanetary Cinematics": "Effet : +2 M€ par événement joué.",
    "Mining Guild": "Effet : production acier +1 sur un bonus acier ou titane.",
    "Tharsis Republic": "Première action : une ville. Effet : +3 M€ par ville à vous, production M€ +1 par ville.",
    "Saturn Systems": "Effet : production M€ +1 par badge jovien joué.",
    "ThorGate": "La centrale standard coûte 3 M€ de moins.",
    "United Nations Mars Initiative": "Action : 3 M€ → NT +1, si votre NT a monté cette génération.",
    "Point Luna": "Effet : 1 carte par badge Terre joué.",
    "Robinson Industries": "Action : 4 M€ → +1 à votre plus faible production.",
    "Valley Trust": "Première action : piochez 3 préludes, jouez-en 1.",
    "Vitor": "Première action : financez une récompense gratuite. Effet : +3 M€ par carte à PV.",
    "Beginner Corporation": "10 cartes gratuites.",
}

SYNTHETIC = {"behavior", "action"}


def card_text(card):
    parts = []
    behavior = dict(card.get("behavior", {}))
    if behavior:
        parts.append(behavior_text(behavior))
    if "firstAction" in card and card["name"] not in SPECIAL:
        parts.append("Première action : " + behavior_text(
            {k: v for k, v in card["firstAction"].items() if k != "text"}))
    if "action" in card:
        parts.append(action_text(card))
    d = card.get("cardDiscount")
    if d:
        tag = f" à badge {TAGS[d['tag']]}" if d.get("tag") else ""
        parts.append(f"Vos cartes{tag} coûtent {d['amount']} M€ de moins")
    if card["name"] in SPECIAL:
        parts.append(SPECIAL[card["name"]])
    owed = card.get("startingMegaCredits", 0)
    if card["type"] == "prelude" and owed < 0:
        parts.append(f"Payez {-owed} M€")
    return ". ".join(p.rstrip(".") for p in parts if p)

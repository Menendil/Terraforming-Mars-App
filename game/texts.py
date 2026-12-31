"""Texte français des cartes, généré à partir du JSON (marche aussi pour les cartes custom)."""
from engine import FR, LIMITS, discounts

TYPES = {"animal": "animaux", "microbe": "microbes", "science": "science", "fighter": "chasseurs",
         "floater": "flotteurs", "asteroid": "astéroïdes", "disease": "maladies", "graphene": "graphènes", "camp": "camps"}
TAGS = {"building": "bâtiment", "space": "espace", "science": "science", "power": "énergie",
        "earth": "Terre", "jovian": "jovien", "plant": "plante", "microbe": "microbe",
        "animal": "animal", "city": "ville", "wild": "joker", "venus": "Vénus"}


def amount(v):
    if isinstance(v, int):
        return str(v)
    per = f" par {v['per']}" if v.get("per", 1) > 1 else " par"
    out, each = [], v.get("each", 1)
    if "tag" in v:
        who = " adverse" if v.get("others") else " en jeu (tous les joueurs)" if v.get("all") else ""
        names = [TAGS[t] for t in (v["tag"] if isinstance(v["tag"], list) else [v["tag"]]) if t in TAGS]
        out.append(f"badge {' ou '.join(names)}{who}")
    if "cities" in v:
        out.append("ville" + (" sur Mars" if v["cities"].get("where") == "onmars" else " en jeu"))
    if "colonies" in v:
        out.append("colonie" + (" en jeu" if v.get("all") else " à vous"))
    if "floaters" in v:
        out.append("flotteur à vous")
    if out:
        return f"{each}{per} " + " et par ".join(out)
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
        out.append({"temperature": f"Température +{2 * n} °C", "oxygen": f"Oxygène +{n} %",
                    "venus": f"Vénus +{2 * n} %"}[name])
    if b.get("tr"):
        out.append(f"NT +{b['tr']}")
    if "ocean" in b:
        out.append(f"Posez {b['ocean'].get('count', 1)} océan(s)"
                   + (" sur la terre" if b["ocean"].get("on") == "land" else "")
                   + (" (le premier joueur choisit la case)" if b["ocean"].get("firstPlayerPlaces") else ""))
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
            out.append(f"Piochez {amount(d.get('count', 1))} carte(s){tag}")
    d = b.get("decreaseAnyProduction")
    if d:
        out.append(f"Un joueur perd {d['count']} production de {FR[d['type']]}")
    if b.get("removeAnyPlants"):
        out.append(f"Retirez jusqu'à {b['removeAnyPlants']} plantes à un joueur")
    if b.get("addResources"):
        out.append(f"+{amount(b['addResources'])} ressource sur cette carte")
    add = b.get("addResourcesToAnyCard")
    for a in add if isinstance(add, list) else [add] if add else []:
        where = f" à badge {TAGS[a['tag']]}" if a.get("tag") else ""
        out.append(f"+{amount(a.get('count', 1))} {TYPES.get(str(a.get('type', '')).lower(), 'ressource')} sur une carte{where}")
    politics = b.get("turmoil", {})
    if politics.get("influenceBonus"):
        out.append("Effet : +1 influence")
    if "sendDelegates" in politics:
        send = politics["sendDelegates"]
        out.append(f"Placez {amount(send['count'])} délégué(s)" + (", dans plusieurs partis si vous voulez"
                                                                   if send.get("manyParties") else " dans un parti"))
    colonies = b.get("colonies", {})
    if "buildColony" in colonies:
        out.append("Installez une colonie" + (" (même là où vous en avez une)" if colonies["buildColony"].get("allowDuplicates") else ""))
    if colonies.get("tradeOffset"):
        out.append(f"Effet : le curseur avance de {colonies['tradeOffset']} avant vos commerces")
    if colonies.get("tradeDiscount"):
        out.append("Effet : commercer coûte 1 ressource de moins")
    if colonies.get("addTradeFleet"):
        out.append("+1 flotte commerciale")
    if b.get("steelValue"):
        out.append("L'acier vaut 1 M€ de plus")
    if b.get("titaniumValue"):
        out.append("Le titane vaut 1 M€ de plus")
    if b.get("greeneryDiscount"):
        out.append(f"Une forêt coûte {8 - b['greeneryDiscount']} plantes")
    return ". ".join(out)


def choice_text(a):
    """Un effet avec ce qu'il fait dépenser : « 1 plante → Gagnez 7 M€ »."""
    if "or" in a:
        return " OU ".join(choice_text(x) for x in a["or"]["behaviors"])
    cost = a.get("spend", {})
    spend = " + ".join(f"{n} {('ressources' if n != 1 else 'ressource') + ' de cette carte' if r == 'resourcesHere' else 'plante' if (r, n) == ('plants', 1) else FR[r]}"
                       for r, n in cost.items() if r in FR or r == "resourcesHere")
    metal = [FR[r] for r, key in (("steel", "canUseSteel"), ("titanium", "canUseTitanium")) if cost.get(key)]
    if metal:
        spend += f" ({' et '.join(metal)} accepté{'s' * (len(metal) > 1)})"
    own = cost.get("resourceFromAnyCard")
    if own:
        spend = f"retirez {own.get('count', 1)} {TYPES[own['type'].lower()]} de vos cartes"
    rest = {k: v for k, v in a.items() if k not in ("spend", "removeResourcesFromAnyCard", "title")}
    r = a.get("removeResourcesFromAnyCard")
    if r:
        spend = f"retirez 1 {TYPES[r['type'].lower()]} d'une carte"
    return (f"{spend} → " if spend else "") + behavior_text(rest)


def action_text(card):
    return "Action : " + choice_text(card["action"])


def requirement_text(card):
    out = []
    for r in card.get("requirements", []):
        word = "max" if r.get("max") else "min"
        if "temperature" in r:
            out.append(f"{word} {r['temperature']} °C")
        elif "oxygen" in r:
            out.append(f"{word} {r['oxygen']} % O₂")
        elif "venus" in r:
            out.append(f"{word} Vénus {r['venus']} %")
        elif "floaters" in r:
            out.append(f"{r['floaters']} flotteurs")
        elif "colonies" in r:
            out.append(f"{word} {r['colonies']} colonie(s) à vous")
        elif "party" in r:
            from turmoil import LABEL
            out.append(f"{LABEL[r['party']]} au pouvoir ou 2 délégués")
        elif "chairman" in r:
            out.append("être président")
        elif "partyLeader" in r:
            out.append(f"chef de {r['partyLeader']} parti(s)")
        elif "tr" in r:
            out.append(f"NT {r['tr']}")
        elif "resourceTypes" in r:
            out.append(f"{r['resourceTypes']} types de ressources différents")
        elif "plantsRemoved" in r:
            out.append("un joueur a retiré les plantes d'un autre cette génération")
        elif "oceans" in r:
            out.append(f"{word} {r['oceans']} océans")
        elif "tag" in r:
            out.append(f"{r.get('count', 1)} badge(s) {TAGS[r['tag']]}")
        elif "production" in r:
            out.append(f"production de {FR[r['production']]}")
        elif "greeneries" in r:
            out.append(f"{r['greeneries']} forêt à vous")
        elif "cities" in r:
            out.append(f"{r['cities']} ville(s) " + ("en jeu" if r.get("all") else "à vous")
                       + (" à côté d'un océan" if card.get("nextTo") else ""))
    return ", ".join(out)


def points_text(card):
    v = card.get("victoryPoints")
    if v is None:
        return ""
    if isinstance(v, int):
        return f"{v} PV"
    if card["name"] == "St. Joseph of Cupertino Mission":
        return "1 PV / cathédrale"
    if v == "special":
        return "3 PV si vie trouvée"
    if "resourcesHere" in v:
        if v.get("per"):
            return f"1 PV / {v['per']} ressources"
        return f"{v.get('each', 1)} PV / ressource"
    if "tag" in v:
        return f"1 PV / badge {TAGS[v['tag']]}"
    if "colonies" in v:
        return f"1 PV / {v.get('per', 1)} colonies en jeu"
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
    # Vénus
    "Air-Scrapping Expedition": "+3 flotteurs sur une carte à badge Vénus.",
    "Atmoscoop": "Température +4 °C OU Vénus +4 %.",
    "Comet for Venus": "Retirez jusqu'à 4 M€ à un joueur ayant un badge Vénus.",
    "Dirigibles": "Effet : pour une carte à badge Vénus, les flotteurs d'ici valent 3 M€.",
    "Freyja Biodomes": "+2 microbes ou animaux sur une carte à badge Vénus.",
    "Venusian Plants": "+1 microbe ou animal sur une carte à badge Vénus.",
    "Io Sulphur Research": "Piochez 1 carte, ou 3 avec au moins 3 badges Vénus.",
    "Sponsored Academies": "Défaussez 1 carte puis piochez-en 3. Les adversaires piochent 1 carte.",
    "Stratospheric Birds": "Dépensez 1 flotteur.",
    "Sulphur-Eating Bacteria": "Action : +1 microbe ici OU retirez-en autant que voulu : +3 M€ chacun.",
    "Venusian Animals": "Effet : +1 animal ici par badge science joué, celui-ci compris.",
    "Luxury Foods": "",
    # Colonies
    "Air Raid": "Dépensez 1 flotteur. Volez 5 M€ à un joueur.",
    "Community Services": "Production M€ +1 par carte sans badge, celle-ci comprise.",
    "Conscription": "Votre prochaine carte coûte 16 M€ de moins.",
    "Ecology Research": "+1 animal sur une carte et +2 microbes sur une carte.",
    "Jupiter Floating Station": "Action : +1 flotteur sur une carte à badge jovien OU 1 M€ par flotteur ici (4 au plus).",
    "Martian Zoo": "Effet : +1 animal ici par badge Terre joué. Action : 1 M€ par animal ici.",
    "Market Manipulation": "Avancez le curseur d'une tuile colonie et reculez celui d'une autre.",
    "Minority Refuge": "Production M€ -2. Installez une colonie.",
    "Pioneer Settlement": "Production M€ -2. Installez une colonie.",
    "Productive Outpost": "Recevez le bonus de toutes vos colonies.",
    "Quantum Communications": "Production M€ +1 par colonie en jeu.",
    "Spin-off Department": "Effet : piochez 1 carte par carte à 20 M€ ou plus jouée.",
    "Titan Floating Launch-pad": "Action : +1 flotteur sur une carte à badge jovien OU dépensez-en 1 d'ici pour commercer gratuitement.",
    "Titan Shuttles": "Action : +2 flotteurs sur une carte à badge jovien OU retirez X flotteurs d'ici : +X titane.",
    # Prélude 2
    "Ceres Tech Market": "Action : défaussez des cartes, 2 M€ chacune.",
    "L1 Trade Terminal": "+1 ressource sur 3 cartes au plus qui en ont déjà.",
    "Cloud Tourism": "Production M€ +1 par paire de badges Terre et Vénus.",
    "Venus Orbital Survey": "Action : révélez 2 cartes. Prenez les cartes Vénus, achetez ou défaussez les autres.",
    "Venus Shuttles": "Action : 12 M€ (-1 par badge Vénus) → Vénus +2 %.",
    "Venus Trade Hub": "Effet : +3 M€ à chacun de vos commerces.",
    "Unexpected Application": "Défaussez 1 carte.",
    "Nirgal Enterprises": "Effet : jalons et récompenses sont gratuits pour vous.",
    "Palladin Shipping": "Effet : +1 titane par événement espace joué.",
    "Sagitta Frontier Services": "Piochez 1 carte sans badge. Effet : +4 M€ par carte sans badge jouée, celle-ci comprise, "
                                 "et +1 M€ par carte à 1 seul badge.",
    "Ecotec": "Effet : par badge plante, microbe ou animal joué, ceux-ci compris, +1 plante ou +1 microbe sur une carte.",
    "Spire": "Première action : piochez 4 cartes, puis défaussez-en 3. Effet : +1 science ici par carte à 2 badges ou plus "
             "jouée, celle-ci comprise. Une science vaut 2 M€ pour un projet standard.",
    "Applied Science": "Action : 1 science d'ici → 1 ressource standard OU +1 ressource sur une autre carte qui en a déjà.",
    "Board of Directors": "Action : piochez 1 prélude. Défaussez-le, ou jouez-le pour 12 M€ et 1 ressource d'ici.",
    "Floating Trade Hub": "Action : +2 flotteurs sur une carte OU retirez X flotteurs d'ici : X fois la même ressource standard.",
    "Focused Organization": "Gagnez 1 ressource standard. Action : défaussez 1 carte et 1 ressource standard : "
                            "piochez 1 carte et gagnez 1 ressource standard.",
    "Industrial Complex": "Vos productions inférieures à 1 passent à 1.",
    "Main Belt Asteroids": "Effet : +1 titane par astéroïde ajouté ici.",
    "Nobel Prize": "Piochez 2 cartes à prérequis.",
    "Preservation Program": "Effet : à chaque génération, le premier NT gagné pendant la phase d'action est perdu.",
    "Project Eden": "Posez un océan, une ville et une forêt. Défaussez 3 cartes.",
    "Recession": "Chaque adversaire perd 5 M€ et 1 production de M€.",
    "Soil Bacteria": "Effet : +1 plante par badge plante ou microbe joué, celui-ci compris.",
    "Suitable Infrastructure": "Effet : +2 M€ à chaque action qui augmente vos productions.",
    "Terraforming Deal": "Effet : +2 M€ par NT gagné.",
    "World Government Advisor": "Action : faites progresser un paramètre global, sans NT ni bonus.",
    "Atmospheric Enhancers": "Piochez 2 cartes à flotteurs.",
    "Planetary Alliance": "Piochez 1 carte à badge jovien et 1 carte à badge Vénus.",
    "Venus Contract": "Effet : +3 M€ à chaque cran dont vous augmentez Vénus.",
    "Colony Trade Hub": "Effet : +2 M€ à chaque colonie installée, par n'importe quel joueur.",
    "Early Colonization": "Avancez de 2 le curseur de toutes les tuiles colonie, puis installez une colonie.",
    "Old Mining Colony": "Défaussez 1 carte.",
    "Corridors of Power": "Effet : piochez 1 carte chaque fois que vous devenez chef d'un parti.",
    "High Circles": "Piochez 1 carte qui demande un parti.",
    "Red Appeasement": "Personne d'autre ne doit avoir passé. Compte comme passer : votre génération s'arrête.",
    "Special Permit": "Volez 4 plantes à un joueur.",
    "Frontier Town": "Production énergie -1. Posez une ville : le bonus de la case compte 3 fois.",
    "WG Project": "Piochez 3 préludes, jouez-en 1.",
    # Turmoil
    "Banned Delegate": "Retirez un délégué qui n'est pas chef de parti.",
    "Cultural Metropolis": "Placez 2 délégués dans un parti.",
    "GMO Contract": "Effet : +2 M€ par badge plante, animal ou microbe joué, celui-ci compris.",
    "Recruitment": "Remplacez un délégué neutre, qui n'est pas chef, par un des vôtres.",
    "Red Tourism Wave": "+1 M€ par case vide à côté de vos tuiles.",
    "Vote Of No Confidence": "Remplacez le président neutre par un de vos délégués. NT +1.",
    # Cartes inédites
    "Bourse d'Olympe": "Action : défaussez 1 carte et gagnez la moitié de son coût en M€, arrondie en dessous, 8 au plus.",
    "Syndicat des huit heures": "Effet : quand vous passez en premier, piochez 1 carte et gagnez 3 M€.",
    "Dernier convoi": "Perdez 2 NT.",
    "Caisson d'hibernation": "Placez 4 cubes ici. Effet : à chaque production, retirez 1 cube et gagnez 8 M€.",
    "Colloque interplanétaire": "Chaque adversaire pioche 1 carte.",
    "Sanctuaire boréal": "Action, tant qu'il fait -10 °C ou moins : +1 animal ici.",
    "Presse d'opposition": "Effet : +5 M€ quand un adversaire prend un jalon ou finance une récompense.",
    # Promo
    "Interplanetary Trade": "Production M€ +1 par badge différent en jeu, celui-ci compris.",
    "Project Inspection": "Refaites une action de carte déjà utilisée cette génération.",
    "Hi-Tech Lab": "Action : dépensez X énergie, piochez X cartes, gardez-en 1.",
    "Energy Market": "Action : 2 M€ par énergie OU production énergie -1 : +8 M€.",
    "Law Suit": "Volez 3 M€ à un joueur qui vous a attaqué cette génération. Il reçoit cette carte.",
    "Asteroid Rights": "Action : 1 M€ : +1 astéroïde sur une carte OU retirez-en 1 d'ici : production M€ +1 ou +2 titane.",
    "Cutting Edge Technology": "Effet : vos cartes avec prérequis coûtent 2 M€ de moins.",
    "Crash Site Cleanup": "Gagnez 1 titane OU 2 acier.",
    "Mohole Lake": "Action : +1 microbe ou animal sur une carte.",
    "Topsoil Contract": "Effet : +1 M€ par microbe ajouté à vos cartes.",
    "Asteroid Deflection System": "Action : révélez et défaussez une carte. Badge espace : +1 astéroïde ici.",
    "Potatoes": "Dépensez 2 plantes.",
    "Meat Industry": "Effet : +2 M€ par animal ajouté à vos cartes.",
    "Advertising": "Effet : production M€ +1 par carte à 20 M€ ou plus jouée.",
    "Great Dam (promo)": "Tuile à côté d'un océan.",
    "Saturn Surfing": "Action : retirez 1 flotteur d'ici : 1 M€ par flotteur, celui-ci compris (5 au plus).",
    "Astra Mechanica": "Reprenez en main 2 événements déjà joués (sauf tuiles spéciales).",
    "St. Joseph of Cupertino Mission": "Action : 5 M€ (acier accepté) : cathédrale dans une ville. Son propriétaire peut payer 2 M€ pour piocher 1 carte.",
    "Carbon Nanosystems": "Effet : +1 graphène ici par badge science joué, celui-ci compris. Un graphène vaut 4 M€ pour une carte espace ou ville.",
    "Cyberia Systems": "Copiez la production de 2 de vos cartes bâtiment au plus.",
    "Hermetic Order of Mars": "+1 M€ par case vide à côté de vos tuiles.",
    "Homeostasis Bureau": "Effet : +3 M€ quand vous augmentez la température d'un cran.",
    "Kaguya Tech": "Remplacez une de vos forêts par une ville, sans contrainte de voisinage. L'oxygène ne change pas.",
    "Mars Nomads": "Placez les nomades sur une case libre, où l'on ne peut plus poser de tuile. Action : déplacez-les sur une case voisine et prenez son bonus.",
    "Neptunian Power Consultants": "Effet : à chaque océan posé, vous pouvez payer 5 M€ (acier accepté) : production énergie +1 et 1 ressource ici.",
    "Martian Lumber Corp": "Effet : pour une carte bâtiment, une plante vaut 3 M€.",
    "Red Ships": "Action : +1 M€ par ville ou tuile spéciale à côté d'un océan.",
    "Solar Logistics": "Effet : piochez 1 carte quand un joueur joue un événement espace.",
    "Teslaract": "Action : production énergie -1, production plantes +1.",
    "Supercapacitors": "Effet : à la production, vous choisissez combien d'énergie devient de la chaleur.",
    "Soil Enrichment": "Retirez 1 microbe d'une de vos cartes : +5 plantes.",
    "Hospitals": "Effet : +1 maladie ici à chaque ville posée.",
    "Vermin": "Effet : +1 animal ici à chaque ville posée. À 10 animaux ici, chaque joueur a -1 PV par ville à la fin.",
    "Public Plans": "Révélez des cartes de votre main : +1 M€ chacune.",
    "Shipment to Earth": "Dépensez 3 plantes et 3 acier.",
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
    for d in discounts(card):
        tag = f" à badge {TAGS[d['tag']]}" if d.get("tag") else ""
        parts.append(f"Vos cartes{tag} coûtent {d['amount']} M€ de moins")
    if card["name"] in SPECIAL:
        parts.append(SPECIAL[card["name"]])
    owed = card.get("startingMegaCredits", 0)
    if card["type"] == "prelude" and owed < 0:
        parts.append(f"Payez {-owed} M€")
    return ". ".join(p.rstrip(".") for p in parts if p)

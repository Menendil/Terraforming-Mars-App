"""Les parties enregistrées : écrire, lister, supprimer, exporter, importer. Commun au téléphone et au PC.

Une sauvegarde est un fichier JSON : la graine du hasard et tous les choix, rejoués à l'ouverture.
"""
import json
import os
import re
import time
from pathlib import Path

from view import NO_HOMEMADE, PALETTE, replay

RULES = 9            # version des règles de cette application (voir engine.Game)
BIGGEST = 5_000_000  # octets : bien plus qu'une longue partie


def clean(name):
    return re.sub(r"[^\w \-]", "", str(name)).strip()[:40].strip() or "partie"


class Saves:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.auto = None        # nom de la sauvegarde automatique de la partie en cours
        self.generation = None  # dernière génération enregistrée automatiquement, ou celle du départ
        self.last = None        # {"generation", "time"} : ce que l'écran affiche

    def path(self, name):
        return self.folder / f"{clean(name)}.json"

    def free_name(self, name):
        """Un nom qui n'écrase aucune sauvegarde."""
        name, n = clean(name), 2
        wanted = name
        while self.path(name).exists():
            name, n = f"{wanted[:35].strip()} - {n}", n + 1
        return name

    def write(self, name, game, meta, history, auto=False):
        """Écrit à côté puis remplace : une coupure au mauvais moment n'abîme pas l'ancien fichier."""
        self.put(name, {"date": time.strftime("%d/%m/%Y %H:%M"), "generation": game.generation, "over": game.over, "auto": auto,
                        "map": game.board["name"], "meta": meta, "history": history})
        return clean(name)

    def put(self, name, data):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.path(name)
        draft = path.with_suffix(".tmp")
        draft.write_text(json.dumps(data), encoding="utf-8")
        os.replace(draft, path)

    def read(self, name):
        return json.loads(self.path(name).read_text(encoding="utf-8"))

    def list(self):
        out = []
        for f in sorted(self.folder.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                names, ais = data["meta"]["names"], data["meta"].get("ais") or []
                humans = [n for i, n in enumerate(names) if not (i < len(ais) and ais[i])]
                out.append({"name": f.stem, "date": data["date"], "generation": data["generation"], "players": names, "humans": humans,
                            "auto": bool(data.get("auto")), "over": bool(data.get("over")), "map": data.get("map") or ""})
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
        return out

    # ------------------------------------------------------------ automatique, à la fin de chaque génération
    def follow(self, game, name=None):
        """Nouvelle partie ou partie rouverte. Reprendre une sauvegarde automatique continue la même ;
        reprendre une ancienne sauvegarde manuelle en ouvre une autre, pour ne pas effacer la suite déjà jouée."""
        self.auto = name
        self.generation, self.last = game.generation, None

    def after_move(self, game, meta, history):
        """Enregistre si une génération vient de finir. Un échec ne doit jamais gêner la partie."""
        now = "fin" if game.over else game.generation
        if now == self.generation:
            return
        self.generation = now
        try:
            self.auto = self.auto or self.free_name(time.strftime("Auto %Y-%m-%d %Hh%M"))
            self.write(self.auto, game, meta, history, auto=True)
            self.last = {"generation": game.generation, "over": game.over, "time": time.strftime("%H:%M")}
        except OSError:
            self.last = {"failed": True}

    # ------------------------------------------------------------ export et import
    def export(self, name):
        data = self.read(name)
        return dict(data, name=clean(name))

    def take(self, name, text):
        """Ajoute une partie venue d'un autre appareil, après l'avoir rejouée pour la vérifier."""
        if len(text) > BIGGEST:
            raise ValueError("Ce fichier est trop gros pour une sauvegarde")
        try:
            data = json.loads(text)
            meta, history = data["meta"], data["history"]
            newer = meta.get("rules", 1) > RULES
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise ValueError("Ce fichier n'est pas une sauvegarde du jeu") from None
        if newer:
            raise ValueError("Cette partie vient d'une version plus récente du jeu : mettez l'application à jour")
        if isinstance(meta, dict) and isinstance(meta.get("ext"), dict) and meta["ext"].get("inedites", "off") != "off":
            raise ValueError(NO_HOMEMADE)
        try:
            names, colors = meta["names"], meta.get("colors") or []
            assert 1 <= len(names) <= 5 and all(isinstance(n, str) and 0 < len(n) <= 40 for n in names)
            assert all(type(c) is int and 0 <= c < PALETTE for c in colors)
            assert len(meta.get("ais") or names) == len(names)
            game = replay({"meta": meta, "history": history})
        except Exception:  # le contenu d'un fichier reçu peut être n'importe quoi
            raise ValueError("Cette sauvegarde est abîmée : la partie ne peut pas être rejouée") from None
        date = data.get("date")
        name = self.free_name(data.get("name") or re.sub(r"\.json$", "", str(name)))
        self.put(name, {"date": date if isinstance(date, str) and len(date) < 20 else time.strftime("%d/%m/%Y %H:%M"),
                        "generation": game.generation, "over": game.over, "auto": False, "map": game.board["name"],
                        "meta": meta, "history": history})
        return name

    def ask(self, msg):
        """Demandes de la fenêtre des sauvegardes : {"op": list | delete | export | import, "name", "text"}."""
        out = {"type": "library"}
        try:
            op, name = msg["op"], str(msg.get("name", ""))
            if op == "delete":
                self.path(name).unlink()
            elif op == "export":
                out["file"] = {"name": clean(name) + ".json", "text": json.dumps(self.export(name))}
            elif op == "import":
                out["note"] = f"« {self.take(name, str(msg['text']))} » est ajoutée à vos sauvegardes."
            elif op != "list":
                raise ValueError("Demande inconnue")
        except FileNotFoundError:
            out["error"] = "Cette sauvegarde n'existe plus."
        except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
            out["error"] = str(e)
        out["saves"] = self.list()
        return out

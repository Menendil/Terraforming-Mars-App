"""Le PC dans une partie à plusieurs appareils : ce que MainActivity.java fait sur un téléphone.

La page (web/pc.js) appelle call() ; les messages pour la page passent par une file lue par /events.
"""
import json
import queue
import threading

from host import LOCAL, Host
from saves import Saves


def shut(sock):
    """Ferme pour de bon : shutdown débloque aussi le fil qui attend sur cette connexion."""
    for step in (lambda: sock.shutdown(2), sock.close):
        try:
            step()
        except OSError:
            pass


class Peer:
    """Une liaison : un message JSON par ligne, dans les deux sens."""

    def __init__(self, sock):
        self.sock, self.out = sock, queue.Queue()

    def start(self, line, closed):
        threading.Thread(target=self.write, daemon=True).start()
        threading.Thread(target=self.read, args=(line, closed), daemon=True).start()

    def read(self, line, closed):
        buffer = b""
        try:
            while True:
                data = self.sock.recv(65536)
                if not data:
                    break
                *lines, buffer = (buffer + data).split(b"\n")
                for one in lines:
                    line(one.decode("utf-8", "replace"))
        except OSError:
            pass  # liaison coupée
        self.close()
        closed()

    def write(self):
        while True:
            text = self.out.get()
            if text is None:
                return
            try:
                self.sock.sendall(text.encode() + b"\n")
            except OSError:
                return self.close()

    def send(self, text):
        self.out.put(text)

    def close(self):
        self.out.put(None)
        shut(self.sock)


class Link:
    def __init__(self, backend, saves):
        """backend : fabrique du transport (bluetooth.Windows), créée à la première utilisation."""
        self.make, self.radio, self.saves = backend, None, saves
        self.lock = threading.RLock()
        self.page = None       # file de la page ouverte
        self.session = 0       # change à chaque départ : les anciens fils sont ignorés
        self.info = None       # partie en cours : {"code", "address"} pour l'hôte, {} pour un invité
        self.game = self.server = self.peer = None
        self.guests = {}

    # ------------------------------------------------------------ page
    def attach(self):
        """Une page s'ouvre (ou se recharge) : elle reprend la partie en cours."""
        with self.lock:
            if self.page:
                self.emit("replaced")
            self.page = queue.Queue()
            if self.info is not None:
                self.emit("connected", **self.info)
            return self.page

    def detach(self, page):
        with self.lock:
            if self.page is page:
                self.page = None

    def emit(self, kind, **data):
        self.to_page(json.dumps(dict(data, type=kind), ensure_ascii=False))

    def to_page(self, text):
        page = self.page
        if page:
            page.put(text)

    def call(self, name, args):
        if name not in ("start_host", "find", "devices", "join", "send", "leave", "library"):
            raise ValueError("Demande inconnue")
        try:
            getattr(self, name)(*map(str, args))
        except OSError as e:
            self.emit("error", error=str(e))

    def backend(self):
        if self.radio is None:
            self.radio = self.make()
        return self.radio

    # ------------------------------------------------------------ hôte
    def start_host(self, code):
        with self.lock:
            self.leave()
            self.server, address = self.backend().listen()
            self.game = Host(self.saves)
            self.info = {"code": code, "address": address}
            self.emit("hosting", **self.info)
            threading.Thread(target=self.accept, args=(self.server, self.session), daemon=True).start()

    def accept(self, server, mine):
        number = 0
        while mine == self.session:
            try:
                sock = server.accept()[0]
            except OSError:
                return  # partie quittée
            number += 1
            name, peer = f"guest{number}", Peer(sock)
            with self.lock:
                if mine != self.session:
                    return peer.close()
                self.guests[name] = peer
            peer.start(lambda text, name=name: self.receive(mine, name, text), lambda name=name: self.lost(mine, name))

    def receive(self, mine, conn, text):
        with self.lock:
            if mine == self.session and self.game:
                self.route(self.game.receive(conn, text))

    def lost(self, mine, conn):
        with self.lock:
            if mine == self.session and self.guests.pop(conn, None):
                self.route(self.game.disconnect(conn))

    def route(self, messages):
        for conn, text in messages:
            if conn == LOCAL:
                self.to_page(text)
            elif conn in self.guests:
                self.guests[conn].send(text)

    # ------------------------------------------------------------ invité
    def join(self, address):
        self.open(lambda: self.backend().connect(address))

    def find(self, code):
        self.open(lambda: self.backend().find("Mars-" + code))

    def open(self, connect):
        self.leave()
        threading.Thread(target=self.connect, args=(connect, self.session), daemon=True).start()

    def connect(self, connect, mine):
        try:
            peer = Peer(connect())
        except OSError as e:
            if mine == self.session:
                self.emit("error", error=str(e))
            return
        with self.lock:
            if mine != self.session:
                return peer.close()
            self.peer, self.info = peer, {}

        def closed():
            with self.lock:
                if mine == self.session:
                    self.leave()
                    self.emit("disconnected")
        peer.start(lambda text: mine == self.session and self.to_page(text), closed)
        self.emit("connected")

    def devices(self):
        self.emit("devices", devices=self.backend().paired())

    # ------------------------------------------------------------ commun
    def library(self, text):
        self.to_page(json.dumps(Saves(self.saves).ask(json.loads(text)), ensure_ascii=False))

    def send(self, text):
        if self.game:
            self.receive(self.session, LOCAL, text)
        elif self.peer:
            self.peer.send(text)

    def leave(self):
        with self.lock:
            self.session += 1
            if self.server:
                self.radio.unpublish()
                shut(self.server)
            for peer in list(self.guests.values()) + ([self.peer] if self.peer else []):
                peer.close()
            self.guests, self.game, self.server, self.peer, self.info = {}, None, None, None, None

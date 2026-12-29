"""Liaison PC : un hôte et un invité reliés par TCP à la place du Bluetooth. python test_link.py"""
import ctypes
import json
import queue
import socket
import sys
import tempfile
import time

import bluetooth
from link import Link


class Tcp:
    """Même interface que bluetooth.Windows, sur le réseau local de la machine."""

    def listen(self):
        server = socket.create_server(("127.0.0.1", 0))
        return server, str(server.getsockname()[1])

    def unpublish(self):
        pass

    def connect(self, address):
        return socket.create_connection(("127.0.0.1", int(address)))

    def paired(self):
        return []


class Page:
    def __init__(self, link, uid, name):
        self.link, self.uid, self.name, self.file, self.last = link, uid, name, link.attach(), {}

    def send(self, **msg):
        self.link.call("send", [json.dumps(msg)])

    def hello(self):
        self.send(type="hello", id=self.uid, name=self.name)

    def wait(self, kind, test=lambda m: True):
        end = time.time() + 10
        while time.time() < end:
            try:
                msg = json.loads(self.file.get(timeout=.1))
            except queue.Empty:
                continue
            if msg["type"] == kind and test(msg):
                return msg
        raise AssertionError(f"{self.name} n'a pas reçu {kind}")


def game(saves):
    host, guest = Page(Link(Tcp, saves), "a", "PC"), Page(Link(Tcp, saves), "b", "Télé")
    host.link.call("start_host", ["1234"])
    address = host.wait("hosting")["address"]
    host.hello()
    guest.link.call("join", [address])
    guest.wait("connected")
    guest.hello()
    guest.send(type="req", path="locals", body={"names": ["Télé", "Zoé"]})
    host.wait("lobby", lambda m: m["players"] == ["PC", "Télé", "Zoé"])
    host.send(type="req", path="new", body={"ext": {"venus": "both"}})
    s = guest.wait("state")["data"]
    mine, first = s["mine"], s["viewer"]  # l'ordre du tour est tiré au sort
    assert len(mine) == 2 and first == mine[0] and s["decision"]["then"]
    guest.send(type="req", path="answer", body={"picks": [0], "then": [0, 1], "move": 0, "seat": first})
    assert guest.wait("state")["data"]["viewer"] == mine[1]
    # la page de l'hôte se recharge : elle retrouve la partie
    host.file = host.link.attach()
    assert host.wait("connected")["code"] == "1234"
    host.hello()
    host.wait("state")
    # l'invité part puis revient, et l'hôte ferme
    guest.link.call("leave", [])
    host.wait("state", lambda m: sorted(m["data"]["offline"]) == ["Télé", "Zoé"])
    guest.link.call("join", [address])
    guest.wait("connected")
    guest.hello()
    assert guest.wait("state")["data"]["mine"] == mine
    host.link.call("leave", [])
    guest.wait("disconnected")
    guest.link.call("join", [address])
    guest.wait("error")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        for _ in range(5):
            game(folder)
    sizes = [ctypes.sizeof(x) for x in (bluetooth.GUID, bluetooth.Address, bluetooth.Endpoint, bluetooth.Service,
                                        bluetooth.Search, bluetooth.Device)]
    if ctypes.sizeof(ctypes.c_void_p) == 8 and ctypes.sizeof(ctypes.c_wchar) == 2:
        assert sizes == [16, 30, 40, 120, 40, 560], sizes  # tailles attendues par Windows 64 bits
    if sys.platform == "win32":
        radio = bluetooth.Windows()
        try:
            print("Bluetooth présent, appareils appairés :", len(radio.paired()))
        except OSError as e:
            assert str(e) == bluetooth.OFF
            print("Pas de Bluetooth sur cette machine : message d'erreur vérifié")
    print("Liaison PC vérifiée (salon, mode hybride, rechargement, coupure, retour)")

"""Bluetooth du PC (Windows 10 et 11), compatible avec l'application Android.

Même service RFCOMM que MainActivity.java. Python sait lire et écrire sur ces connexions, mais pas chercher
un service par son identifiant : cette partie passe par les fonctions de Windows (ctypes, sans dépendance).
"""
import ctypes
import socket
import sys
import uuid

SERVICE = uuid.UUID("7c1c2b0e-5b7e-4d0a-9a51-3f6a8d2e4c11")
OFF = "Bluetooth indisponible : vérifiez que ce PC a le Bluetooth et qu'il est allumé."
AF_BTH, RFCOMM, NS_BTH, ANY_PORT, PHONE = 32, 3, 16, 0xFFFFFFFF, 0x200

c = ctypes
U8, U16, U32, U64, PTR, TEXT = c.c_uint8, c.c_uint16, c.c_uint32, c.c_uint64, c.c_void_p, c.c_wchar_p


class GUID(c.Structure):
    _fields_ = [("a", U32), ("b", U16), ("c", U16), ("d", U8 * 8)]


class Address(c.Structure):  # SOCKADDR_BTH
    _pack_ = 1
    _fields_ = [("family", U16), ("device", U64), ("service", GUID), ("port", U32)]


class SocketAddress(c.Structure):
    _fields_ = [("address", PTR), ("length", c.c_int)]


class Endpoint(c.Structure):  # CSADDR_INFO
    _fields_ = [("local", SocketAddress), ("remote", SocketAddress), ("kind", c.c_int), ("protocol", c.c_int)]


class Service(c.Structure):  # WSAQUERYSETW
    _fields_ = [("size", U32), ("name", TEXT), ("service", c.POINTER(GUID)), ("version", PTR), ("comment", TEXT),
                ("namespace", U32), ("provider", PTR), ("context", TEXT), ("protocols", U32), ("protocol_list", PTR),
                ("query", TEXT), ("endpoints", U32), ("endpoint", c.POINTER(Endpoint)), ("flags", U32), ("blob", PTR)]


class Search(c.Structure):  # BLUETOOTH_DEVICE_SEARCH_PARAMS
    _fields_ = [("size", U32), ("authenticated", c.c_int), ("remembered", c.c_int), ("unknown", c.c_int),
                ("connected", c.c_int), ("inquiry", c.c_int), ("timeout", U8), ("radio", PTR)]


class Device(c.Structure):  # BLUETOOTH_DEVICE_INFO
    _fields_ = [("size", U32), ("address", U64), ("kind", U32), ("connected", c.c_int), ("remembered", c.c_int),
                ("authenticated", c.c_int), ("seen", U16 * 8), ("used", U16 * 8), ("name", c.c_wchar * 248)]


def guid():
    return GUID.from_buffer_copy(SERVICE.bytes_le)


def text(address):
    return ":".join(f"{address:012X}"[i:i + 2] for i in range(0, 12, 2))


class Windows:
    """Ce dont link.py a besoin : écouter, chercher, lister, se connecter."""

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("Le Bluetooth sur PC demande Windows 10 ou 11.")
        self.ws = c.WinDLL("ws2_32", use_last_error=True)
        for name in ("connect", "bind"):
            getattr(self.ws, name).argtypes = [c.c_size_t, PTR, c.c_int]
        self.ws.getsockname.argtypes = [c.c_size_t, PTR, PTR]
        self.ws.WSASetServiceW.argtypes = [PTR, c.c_int, U32]
        self.bt = c.WinDLL("BluetoothApis", use_last_error=True)
        self.bt.BluetoothFindFirstDevice.argtypes = [PTR, PTR]
        self.bt.BluetoothFindFirstDevice.restype = PTR
        self.bt.BluetoothFindNextDevice.argtypes = [PTR, PTR]
        self.bt.BluetoothFindDeviceClose.argtypes = [PTR]
        for name in ("BluetoothEnableDiscovery", "BluetoothEnableIncomingConnections"):
            getattr(self.bt, name).argtypes = [PTR, c.c_int]
        self.published = None

    def socket(self):
        try:
            return socket.socket(AF_BTH, socket.SOCK_STREAM, RFCOMM)
        except OSError:
            raise OSError(OFF) from None

    def listen(self):
        """Ouvre le service ; renvoie (connexion en écoute, adresse de ce PC)."""
        sock = self.socket()
        try:
            here = Address(AF_BTH, 0, GUID(), ANY_PORT)
            size = c.c_int(c.sizeof(here))
            if self.ws.bind(sock.fileno(), c.byref(here), size) or \
                    self.ws.getsockname(sock.fileno(), c.byref(here), c.byref(size)):
                raise OSError(OFF)
            sock.listen(4)
            self.publish(here)
        except OSError:
            sock.close()
            raise
        self.bt.BluetoothEnableIncomingConnections(None, 1)
        self.bt.BluetoothEnableDiscovery(None, 1)  # utile pour appairer un téléphone
        return sock, text(here.device)

    def publish(self, here):
        ident, end = guid(), Endpoint()
        end.local = SocketAddress(c.addressof(here), c.sizeof(here))
        end.remote = SocketAddress(c.addressof(here), c.sizeof(here))
        end.kind, end.protocol = socket.SOCK_STREAM, RFCOMM
        entry = Service(size=c.sizeof(Service), name="Mars", service=c.pointer(ident), namespace=NS_BTH,
                        endpoints=1, endpoint=c.pointer(end))
        if self.ws.WSASetServiceW(c.byref(entry), 0, 0):
            raise OSError(OFF)
        self.published = (entry, here, end, ident)  # à garder en mémoire jusqu'à unpublish

    def unpublish(self):
        if self.published:
            self.ws.WSASetServiceW(c.byref(self.published[0]), 2, 0)
            self.published = None

    def connect(self, address):
        """Se connecte au service Mars de cet appareil (sans appairage)."""
        sock = self.socket()
        there = Address(AF_BTH, int(address.replace(":", ""), 16), guid(), 0)  # port 0 : Windows cherche le service
        if self.ws.connect(sock.fileno(), c.byref(there), c.sizeof(there)):
            sock.close()
            raise OSError("Connexion impossible. L'hôte a-t-il créé la partie ?")
        return sock

    def scan(self, inquiry):
        """Appareils connus et, avec inquiry, ceux qui sont visibles autour (une dizaine de secondes)."""
        self.socket().close()  # erreur claire si le Bluetooth est éteint
        search = Search(c.sizeof(Search), 1, 1, int(inquiry), 1, int(inquiry), 8, None)
        found, device = [], Device(size=c.sizeof(Device))
        handle = self.bt.BluetoothFindFirstDevice(c.byref(search), c.byref(device))
        while handle:
            found.append({"name": device.name, "address": text(device.address), "paired": bool(device.authenticated),
                          "known": bool(device.remembered), "phone": device.kind & 0x1F00 == PHONE})
            device = Device(size=c.sizeof(Device))
            if not self.bt.BluetoothFindNextDevice(handle, c.byref(device)):
                self.bt.BluetoothFindDeviceClose(handle)
                break
        return found

    def paired(self):
        return [d for d in self.scan(False) if d["paired"]]

    def find(self, name):
        """Connexion à l'hôte qui porte ce nom. Windows garde parfois l'ancien nom d'un téléphone, ou aucun :
        on essaie alors les téléphones dont le nom n'est pas sûr. Seul celui qui a ouvert le jeu répond."""
        found = self.scan(True)
        sure = [d for d in found if d["name"] == name]
        maybe = [d for d in found if d["phone"] and d["name"] != name and not d["name"].startswith("Mars-")
                 and (d["known"] or not d["name"])]
        for d in sure + maybe:
            try:
                return self.connect(d["address"])
            except OSError:
                continue
        raise OSError("Hôte introuvable. Vérifiez le code et rendez le téléphone hôte visible, puis réessayez.")

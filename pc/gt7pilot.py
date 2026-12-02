"""GT7 robotpilóta – Windows.

Saját Remote Play kapcsolattal (gt7rp.dll, a nyílt forrású chiaki-ng könyvtárra
építve) közvetlenül a PS5-nek küldi a kontroller-bemenetet, közben pedig a GT7
telemetriáját olvassa és rögzíti. Nincs szükség Pyluxra, és semmilyen PSN-jelszót
vagy belépőkulcsot nem tárol: csak a fiókazonosítót és a párosítás kulcsait.

Használat (a gt7pilot.exe mellett egy parancssorban):
  gt7pilot parositas <PS5 IP>              egyszeri párosítás a PS5-tel
  gt7pilot teszt  <PS5 IP>                 kapcsolat- és kontrollerpróba
  gt7pilot figyel <PS5 IP>                 csak élő adatok és rögzítés
  gt7pilot kiserlet <PS5 IP> <név|mind>    automatikus kísérlet(ek)
  gt7pilot lista                           a kísérletek listája

Vészleállítás: ESC vagy Ctrl+C – minden pedált és a kormányt azonnal elengedi.
"""
import math
import os
import socket
import struct
import sys
import threading
import time
from datetime import datetime

from Crypto.Cipher import Salsa20

KEY = b"Simulator Interface Packet GT7 ver 0.0"[:32]
VARIANTS = [("A", 0xDEADBEAF), ("B", 0xDEADBEEF), ("~", 0x55FABB4F)]
MAGIC = 0x47375330
RECV_PORT, SEND_PORT = 33740, 33739


# --------------------------------------------------------------------------- telemetria

def decrypt(packet):
    if len(packet) < 0x44:
        return None, None
    iv1 = struct.unpack_from("<I", packet, 0x40)[0]
    for name, const in VARIANTS:
        nonce = struct.pack("<II", iv1 ^ const, iv1)
        d = Salsa20.new(key=KEY, nonce=nonce).decrypt(packet)
        if struct.unpack_from("<I", d, 0)[0] == MAGIC:
            return d, name
    return None, None


def parse(d):
    f = lambda o: struct.unpack_from("<f", d, o)[0]
    t = {
        "pos": (f(0x04), f(0x08), f(0x0C)),
        "rpm": f(0x3C),
        "fuel": f(0x44),
        "speed": f(0x4C) * 3.6,
        "tyre_temp": [f(0x60 + 4 * i) for i in range(4)],
        "packet_id": struct.unpack_from("<i", d, 0x70)[0],
        "lap": struct.unpack_from("<h", d, 0x74)[0],
        "flags": struct.unpack_from("<H", d, 0x8E)[0],
        "gear": d[0x90] & 0x0F,
        "throttle": d[0x91],
        "brake": d[0x92],
        "wheel_rps": [f(0xA4 + 4 * i) for i in range(4)],
        "tyre_radius": [f(0xB4 + 4 * i) for i in range(4)],
        "unknown_d4": [f(0xD4 + 4 * i) for i in range(8)],
        "size": len(d),
    }
    t["on_track"] = bool(t["flags"] & 1)
    t["paused"] = bool(t["flags"] & 2)
    t["loading"] = bool(t["flags"] & 4)
    if len(d) >= 0x13C:
        t["steer"] = f(0x128)
    return t


class Telemetry:
    """Háttérszálon fogadja a GT7 csomagokat; a legutolsó állapot a .state-ben."""

    def __init__(self, ps5_ip, heartbeat="C"):
        self.ps5_ip = ps5_ip
        self.heartbeat = heartbeat
        self.state = None
        self.last_time = 0.0
        self.count = 0
        self.undecrypted = 0
        self.sizes = {}
        self.on_packet = None          # (nyers vagy visszafejtett bájtok, változat) -> None
        self._run = True
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", RECV_PORT))
        self.sock.settimeout(0.2)
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        last_hb = 0
        while self._run:
            now = time.time()
            if now - last_hb > 1.0:
                try:
                    self.sock.sendto(self.heartbeat.encode(), (self.ps5_ip, SEND_PORT))
                except OSError as e:
                    print("Heartbeat hiba:", e)
                last_hb = now
            try:
                data, _ = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            d, var = decrypt(data)
            key = f"{var or '?'} {len(data)} bájt"
            self.sizes[key] = self.sizes.get(key, 0) + 1
            if d is None:
                self.undecrypted += 1
                if self.on_packet:
                    self.on_packet(data, None)
                continue
            self.state = parse(d)
            self.last_time = time.time()
            self.count += 1
            if self.on_packet:
                self.on_packet(d, var)

    def alive(self):
        return self.state is not None and time.time() - self.last_time < 1.0

    def close(self):
        self._run = False
        self.sock.close()


# --------------------------------------------------------------------------- rögzítés

class Recorder:
    """Ugyanaz a .gt7log formátum, mint az iPhone-os appé (tools/gt7log.py olvassa)."""

    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        self.path = os.path.join(folder, datetime.now().strftime("GT7_PC_%Y-%m-%d_%H-%M-%S.gt7log"))
        self.f = open(self.path, "wb")
        self.f.write(b"GT7LOG1\n")
        self.t0 = time.time()
        self.heartbeat = "~"
        self.lock = threading.Lock()

    def _rec(self, kind, variant, payload):
        hdr = struct.pack("<BdBBH", kind, time.time() - self.t0, ord(self.heartbeat), ord(variant), len(payload))
        with self.lock:
            self.f.write(hdr + payload)

    def packet(self, data, variant):
        self._rec(1 if variant else 2, variant or "?", bytes(data))

    def marker(self, text):
        print(f"  [jelölés] {text}")
        self._rec(3, "-", text.encode("utf-8"))

    def info(self, text):
        self._rec(4, "-", text.encode("utf-8"))

    def close(self):
        with self.lock:
            self.f.close()


class Abort(Exception):
    pass


# --------------------------------------------------------------------------- kontroller

import base64
import ctypes
import json
import urllib.parse
import urllib.request
import webbrowser

CLIENT_ID = "ba495a24-818c-472b-b12d-ff231c1b5745"
CLIENT_SECRET = "mvaiZkRsAsI1IBkY"
SCOPE = ("psn:clientapp referenceDataService:countryConfig.read pushNotification:webSocket.desktop.connect "
         "sessionManager:remotePlaySession.system.update")
REDIRECT = "https://remoteplay.dl.playstation.net/remoteplay/redirect"
LOGIN_URL = ("https://auth.api.sonyentertainmentnetwork.com/2.0/oauth/authorize?service_entity=urn:service-entity:psn"
             "&response_type=code&client_id=" + CLIENT_ID + "&redirect_uri=" + REDIRECT +
             "&scope=" + urllib.parse.quote(SCOPE) + "&request_locale=en_US&ui=pr&service_logo=ps"
             "&layout_type=popup&smcid=remoteplay&prompt=always&PlatformPrivacyWs1=minimal&")
TOKEN_URL = "https://auth.api.sonyentertainmentnetwork.com/2.0/oauth/token"

BUTTONS = {"CROSS": 1 << 0, "CIRCLE": 1 << 1, "SQUARE": 1 << 2, "TRIANGLE": 1 << 3,
           "LEFT": 1 << 4, "RIGHT": 1 << 5, "UP": 1 << 6, "DOWN": 1 << 7,
           "L1": 1 << 8, "R1": 1 << 9, "L3": 1 << 10, "R3": 1 << 11,
           "OPTIONS": 1 << 12, "SHARE": 1 << 13, "TOUCHPAD": 1 << 14, "PS": 1 << 15}


def config_path():
    return os.path.join(logs_folder(), "ps5.json")


def load_config():
    try:
        with open(config_path()) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    os.makedirs(logs_folder(), exist_ok=True)
    with open(config_path(), "w") as f:
        json.dump(cfg, f, indent=2)


def psn_account_id(redirect_url):
    """A Sony bejelentkezés után kapott címből lekéri a fiókazonosítót.
    Közvetlenül a Sony szerverével beszél; a belépési tokent nem menti el."""
    code = urllib.parse.parse_qs(urllib.parse.urlparse(redirect_url.strip()).query).get("code", [""])[0]
    if not code:
        raise ValueError("A beillesztett címben nincs 'code=' rész.")
    auth = "Basic " + base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    body = urllib.parse.urlencode({"grant_type": "authorization_code", "code": code,
                                   "scope": SCOPE, "redirect_uri": REDIRECT}).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, headers={
        "Authorization": auth, "Content-Type": "application/x-www-form-urlencoded"})
    token = json.load(urllib.request.urlopen(req, timeout=20))["access_token"]
    req = urllib.request.Request(f"{TOKEN_URL}/{token}", headers={"Authorization": auth})
    user_id = int(json.load(urllib.request.urlopen(req, timeout=20))["user_id"])
    return base64.b64encode(user_id.to_bytes(8, "little")).decode()


def load_rp():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    if hasattr(os, "add_dll_directory"):
        os.add_dll_directory(base)
    name = "gt7rp.dll" if os.name == "nt" else "libgt7rp.so"
    lib = ctypes.CDLL(os.path.join(base, name))
    lib.gt7rp_register.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32,
                                   ctypes.c_char_p, ctypes.c_char_p]
    lib.gt7rp_connect.restype = ctypes.c_void_p
    lib.gt7rp_connect.argtypes = [ctypes.c_char_p] * 4
    lib.gt7rp_status.argtypes = [ctypes.c_void_p]
    lib.gt7rp_quit_reason.argtypes = [ctypes.c_void_p]
    lib.gt7rp_quit_reason.restype = ctypes.c_char_p
    lib.gt7rp_last_log.restype = ctypes.c_char_p
    lib.gt7rp_set_controller.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint8, ctypes.c_uint8,
                                         ctypes.c_int16, ctypes.c_int16, ctypes.c_int16, ctypes.c_int16]
    lib.gt7rp_close.argtypes = [ctypes.c_void_p]
    return lib


class Pad:
    """Saját Remote Play kapcsolat. GT7 alapkiosztás: R2 gáz, L2 fék, bal kar kormány."""

    def __init__(self, ps5_ip):
        cfg = load_config()
        if not cfg.get("regist_key"):
            raise Abort("Még nincs párosítva a PS5. Futtasd előbb a párosítást (menü: 4).")
        self.rp = load_rp()
        acc = base64.b64decode(cfg["account_id"])
        self.h = self.rp.gt7rp_connect(ps5_ip.encode(), bytes.fromhex(cfg["regist_key"]),
                                       bytes.fromhex(cfg["morning"]), acc)
        if not self.h:
            raise Abort("Nem sikerült elindítani a Remote Play kapcsolatot.")
        print("Remote Play kapcsolódás...")
        t0 = time.time()
        while True:
            st = self.rp.gt7rp_status(self.h)
            if st == 1:
                break
            if st == -1:
                reason = self.rp.gt7rp_quit_reason(self.h).decode(errors="replace")
                self.rp.gt7rp_close(self.h); self.h = None
                raise Abort(f"A Remote Play kapcsolat nem jött létre: {reason}")
            if time.time() - t0 > 30:
                raise Abort("A Remote Play kapcsolat 30 mp alatt sem jött létre.")
            time.sleep(0.1)
        print("Remote Play kapcsolat él. ✓")
        self.buttons = 0
        self.throttle = self.brake = self.steer = 0.0
        self._send()

    def alive(self):
        return self.h is not None and self.rp.gt7rp_status(self.h) == 1

    def _send(self):
        if self.h is None:
            return
        self.rp.gt7rp_set_controller(self.h, self.buttons, int(self.brake * 255), int(self.throttle * 255),
                                     int(self.steer * 32767), 0, 0, 0)

    def set(self, throttle=None, brake=None, steer=None):
        if throttle is not None:
            self.throttle = min(1.0, max(0.0, throttle))
        if brake is not None:
            self.brake = min(1.0, max(0.0, brake))
        if steer is not None:
            self.steer = min(1.0, max(-1.0, steer))
        self._send()

    def press(self, button, seconds=0.15):
        self.buttons |= BUTTONS[button]
        self._send()
        time.sleep(seconds)
        self.buttons &= ~BUTTONS[button]
        self._send()

    def release(self):
        self.buttons = 0
        self.throttle = self.brake = self.steer = 0.0
        self._send()

    def close(self):
        if self.h is not None:
            self.release()
            time.sleep(0.1)
            self.rp.gt7rp_close(self.h)
            self.h = None


# --------------------------------------------------------------------------- vészleállítás

def esc_pressed():
    if os.name != "nt":
        return False
    import msvcrt
    while msvcrt.kbhit():
        if msvcrt.getch() in (b"\x1b",):
            return True
    return False


class Pilot:
    def __init__(self, tel, pad, rec, max_dist=300.0):
        self.tel, self.pad, self.rec = tel, pad, rec
        self.max_dist = max_dist          # ennyi méter egyenes áll rendelkezésre
        self.origin = None
        self._prev = None                 # (idő, sebesség) az ütközésfigyeléshez

    def set_origin(self):
        s = self.tel.state
        self.origin = (s["pos"][0], s["pos"][2])
        self.rec.marker(f"Kiindulópont: x={self.origin[0]:.1f} z={self.origin[1]:.1f}, "
                        f"rendelkezésre álló egyenes: {self.max_dist:.0f} m")

    def distance(self):
        if not self.origin:
            return 0.0
        x, _, z = self.tel.state["pos"]
        return math.hypot(x - self.origin[0], z - self.origin[1])

    def near_end(self):
        """Igaz, ha a jelenlegi sebességről már fékezni kell, hogy beférjünk az egyenesbe."""
        v = self.tel.state["speed"] / 3.6
        braking = v * v / (2 * 7.0) + 15            # kb. 0,7 g lassulás + 15 m tartalék
        return self.distance() + braking > self.max_dist

    def check(self):
        if esc_pressed():
            raise Abort("ESC – vészleállítás")
        if not self.pad.alive():
            raise Abort("Megszakadt a Remote Play kapcsolat")
        if not self.tel.alive():
            raise Abort("Nem jön telemetria (szünet, menü vagy megszakadt kapcsolat)")
        s = self.tel.state
        if s["paused"]:
            raise Abort("A játék szünetel")
        now = time.time()
        if self._prev and now - self._prev[0] >= 0.25:
            drop = self._prev[1] - s["speed"]
            if drop > 20 and self.pad.brake < 0.5:
                raise Abort(f"Ütközés gyanú: {drop:.0f} km/h-t lassult 0,25 mp alatt fékezés nélkül")
            self._prev = (now, s["speed"])
        elif not self._prev:
            self._prev = (now, s["speed"])

    def hold(self, seconds, throttle=None, brake=None, steer=None, until=None, label=None):
        """Bemenetek tartása adott ideig, vagy amíg az until(state) igaz nem lesz."""
        if label:
            self.rec.marker(label)
        end = time.time() + seconds
        while time.time() < end:
            self.check()
            s = self.tel.state
            if until and until(s):
                return True
            th = throttle(s) if callable(throttle) else throttle
            br = brake(s) if callable(brake) else brake
            if th and th > 0 and self.near_end():
                self.rec.marker(f"Közel az egyenes vége ({self.distance():.0f} m) – fázis vége")
                self.pad.set(throttle=0)
                return True
            st = steer(time.time()) if callable(steer) else steer
            self.pad.set(throttle=th, brake=br, steer=st)
            time.sleep(1 / 60)
        return False

    def resume(self):
        """A kontroller csatlakozásakor a GT7 szünetre vált – ezt oldja fel.
        Előbb az OPTIONS gombbal próbálja, utána a menü kiválasztott pontjával (X)."""
        time.sleep(2.0)                      # a játék ennyi idő alatt vált szünetre
        for attempt, button in enumerate(["OPTIONS", "CROSS", "OPTIONS", "CROSS"]):
            s = self.tel.state
            if s and not s["paused"]:
                if attempt:
                    self.rec.marker("Szünet feloldva")
                    print("Szünet feloldva. ✓")
                return
            print(f"A játék szünetel – {button} gomb...")
            self.pad.press(button, 0.2)
            time.sleep(1.5)
        if self.tel.state and self.tel.state["paused"]:
            raise Abort("A játék szünetel, és nem sikerült folytatni. Nyomd meg a Folytatást a kontrolleren.")

    def speed_hold(self, target):
        """Egyszerű sebességtartó: a gáz/fék a célsebesség eltérésével arányos."""
        def th(s):
            return max(0.0, min(1.0, (target - s["speed"]) * 0.08 + 0.25))
        def br(s):
            return max(0.0, min(1.0, (s["speed"] - target - 5) * 0.05))
        return th, br

    def stop_car(self):
        self.hold(20, throttle=0, brake=0.8, steer=0, until=lambda s: s["speed"] < 2, label="Megállás")
        self.pad.release()


# --------------------------------------------------------------------------- kísérletek

def exp_allo(p):
    p.hold(15, throttle=0, brake=0, steer=0, label="Álló autó, semmi bemenet")
    p.hold(3, throttle=0.6, label="Gázfröccs állva (üresben/fékkel)")
    p.hold(5, throttle=0, label="Elengedve")


def exp_gyorsitas_fekezes(p):
    for i in range(1):
        p.hold(25, throttle=1, brake=0, steer=0, until=lambda s: s["speed"] > 150,
               label="Padlógáz 150 km/h-ig (vagy az egyenes végéig)")
        p.hold(15, throttle=0, brake=1, steer=0, until=lambda s: s["speed"] < 3,
               label="Teljes fékezés megállásig")
        p.hold(2, throttle=0, brake=0, label="Szünet")


def exp_gurulas(p):
    p.hold(25, throttle=1, until=lambda s: s["speed"] > 120, label="Gyorsítás 120 km/h-ig")
    p.hold(10, throttle=0, brake=0, label="Gurulás gáz és fék nélkül")
    p.stop_car()


def exp_kiporgetes(p):
    p.stop_car()
    p.hold(4, throttle=1, brake=0, steer=0, label="Kipörgetés állóból (kapcsold ki a TCS-t!)")
    p.hold(3, throttle=0, label="Gáz elengedve")
    p.stop_car()


def exp_blokkolas(p):
    p.hold(25, throttle=1, until=lambda s: s["speed"] > 120, label="Gyorsítás 120 km/h-ig")
    p.hold(15, throttle=0, brake=1, until=lambda s: s["speed"] < 3,
           label="Blokkoló fékezés (kapcsold ki az ABS-t!)")
    p.pad.release()


def exp_lepcsos_gaz(p):
    p.stop_car()
    for pct in (20, 40, 60, 80, 100):
        p.hold(3, throttle=pct / 100, brake=0, steer=0, label=f"Gáz {pct}%")
    p.stop_car()
    p.hold(25, throttle=1, until=lambda s: s["speed"] > 100, label="Gyorsítás 100 km/h-ig")
    for pct in (20, 40, 60, 80, 100):
        p.hold(2, throttle=0, brake=pct / 100, label=f"Fék {pct}%")
    p.stop_car()


def exp_szlalom(p):
    th, br = p.speed_hold(70)
    p.hold(20, throttle=th, brake=br, steer=0, until=lambda s: s["speed"] > 65, label="Felgyorsítás 70 km/h-ra")
    t0 = time.time()
    p.hold(12, throttle=th, brake=br, steer=lambda t: 0.25 * math.sin(2 * math.pi * 0.5 * (t - t0)),
           label="Szlalom ±25% kormány, 0,5 Hz, 70 km/h")
    p.hold(4, throttle=th, brake=br, steer=0, label="Egyenesen")
    p.stop_car()


def exp_kormany_lepcso(p):
    th, br = p.speed_hold(60)
    p.hold(20, throttle=th, brake=br, steer=0, until=lambda s: s["speed"] > 55, label="Felgyorsítás 60 km/h-ra")
    for st in (0.1, -0.1, 0.2, -0.2):
        p.hold(1.5, throttle=th, brake=br, steer=st, label=f"Kormány {int(st * 100):+d}%")
        p.hold(2.5, throttle=th, brake=br, steer=-st * 0.5, label="Vissza középre")
        p.hold(2, throttle=th, brake=br, steer=0, label="Egyenesen")
    p.stop_car()


EXPERIMENTS = {
    "allo": ("Álló autó", exp_allo),
    "gyorsitas": ("Gyorsítás és teljes fékezés", exp_gyorsitas_fekezes),
    "gurulas": ("Gurulás 120 km/h-ról", exp_gurulas),
    "lepcsos": ("Lépcsős gáz és fék (20–100%)", exp_lepcsos_gaz),
    "kiporgetes": ("Kipörgetés állóból (TCS ki)", exp_kiporgetes),
    "blokkolas": ("Blokkoló fékezés (ABS ki)", exp_blokkolas),
    "szlalom": ("Szlalom 70 km/h-val", exp_szlalom),
    "kormany": ("Rövid kormánymozdulatok 60 km/h-val", exp_kormany_lepcso),
}


# --------------------------------------------------------------------------- parancsok

def logs_folder():
    return os.path.join(os.path.expanduser("~"), "Documents", "GT7Pilot")


def start(ps5_ip):
    rec = Recorder(logs_folder())
    rec.heartbeat = "C"
    tel = Telemetry(ps5_ip, heartbeat="C")
    tel.on_packet = rec.packet
    rec.info(f"PS5={ps5_ip} heartbeat=C program=gt7pilot 1.1")
    print(f"Felvétel: {rec.path}")
    print("Várakozás a GT7 adatokra (a GT7 fusson, és legyél pályán)...")
    t0 = time.time()
    fallback = False
    while not tel.alive():
        if not fallback and time.time() - t0 > 6:
            print("C csomagra nem jön válasz, áttérek a ~ csomagra...")
            tel.heartbeat = rec.heartbeat = "~"
            rec.info("C heartbeatre 6 mp alatt nem jött adat -> ~")
            fallback = True
        if time.time() - t0 > 20:
            print("\nHIBA: 15 mp alatt nem jött adat.")
            print("- Jó a PS5 IP-címe? (PS5: Beállítások > Hálózat > Kapcsolat állapota)")
            print("- A gép ugyanazon az otthoni hálózaton van, mint a PS5?")
            print("- A Windows tűzfal engedi a gt7pilot-ot? (első indításkor rákérdez)")
            tel.close(); rec.close()
            sys.exit(1)
        time.sleep(0.2)
    time.sleep(1)
    print("Adat érkezik. ✓  Csomagok:", tel.sizes)
    return tel, rec


def show(t, tel):
    print(f"\r{t['speed']:6.1f} km/h  {t['rpm']:6.0f} rpm  fok:{t['gear']}  gáz:{t['throttle']:3d}  "
          f"fék:{t['brake']:3d}  kör:{t['lap']}  pályán:{'igen' if t['on_track'] else 'nem'}  "
          f"csomag:{t['size']}  ({tel.count})   ", end="", flush=True)


def cmd_figyel(ps5_ip):
    tel, rec = start(ps5_ip)
    print("Kilépés: Ctrl+C. Jelölés: SZÓKÖZ")
    try:
        while True:
            if os.name == "nt":
                import msvcrt
                while msvcrt.kbhit():
                    if msvcrt.getch() == b" ":
                        rec.marker("Kézi jelölés")
            if tel.state:
                show(tel.state, tel)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        print("\nCsomagok:", tel.sizes)
        tel.close(); rec.close()
        print("Mentve:", rec.path)


def cmd_teszt(ps5_ip):
    tel, rec = start(ps5_ip)
    time.sleep(3)
    print("Látott csomagok (változat, méret):", tel.sizes)

    print("\nKontrollerpróba. Az autó álljon a pályán. (A Pylux és a PS Remote Play legyen bezárva!)")
    print("Enter = indulás, Ctrl+C = kihagyás")
    try:
        input()
    except KeyboardInterrupt:
        tel.close(); rec.close(); return
    pad = None
    try:
        pad = Pad(ps5_ip)
        p = Pilot(tel, pad, rec)
        p.resume()
        p.hold(2, throttle=0.3, label="Próba: 30% gáz")
        got = tel.state["throttle"]
        p.hold(1, throttle=0, brake=0.5, label="Próba: 50% fék")
        got_brake = tel.state["brake"]
        pad.release()
        print(f"\nA játék által látott gáz: {got}/255, fék: {got_brake}/255")
        if got > 5 and got_brake > 5:
            print("✓ A robotpilóta irányítja az autót. Mehetnek a kísérletek!")
        else:
            print("✗ A játék nem kapta meg a bemenetet.")
    except Abort as e:
        print("\nLeállítva:", e)
    finally:
        if pad: pad.close()
        tel.close(); rec.close()
        print("Mentve:", rec.path)


def cmd_kiserlet(ps5_ip, name):
    names = list(EXPERIMENTS) if name == "mind" else [name]
    for n in names:
        if n not in EXPERIMENTS:
            print("Ismeretlen kísérlet:", n); cmd_lista(); return
    print("FIGYELEM: csak egyjátékos módban (pl. Time Trial / Special Stage Route X), soha online!")
    print("Állj meg egy hosszú egyenes elején, az egyenes irányába.")
    d = input("Milyen hosszú az egyenes előtted, méterben? [300]: ").strip()
    max_dist = float(d) if d.replace(".", "").isdigit() else 300.0
    input("Enter = indulás, ESC = vészleállítás. ")
    tel, rec = start(ps5_ip)
    pad = None
    try:
        pad = Pad(ps5_ip)
        p = Pilot(tel, pad, rec, max_dist)
        p.resume()
        for i, n in enumerate(names):
            if i:
                pad.release()
                input("\nÁllítsd vissza az autót egy egyenes elejére (pl. újraindítás), majd Enter... ")
                p.resume()
            title, fn = EXPERIMENTS[n]
            print(f"\n=== {title} ===")
            p.set_origin()
            rec.marker(f"KÍSÉRLET KEZDETE | {n} | {title}")
            fn(p)
            pad.release()
            rec.marker(f"KÍSÉRLET VÉGE | {n}")
            time.sleep(2)
        print("\nKész. ✓")
    except (Abort, KeyboardInterrupt) as e:
        rec.marker(f"MEGSZAKÍTVA | {e}")
        print("\nLeállítva:", e or "Ctrl+C")
    finally:
        if pad: pad.close()
        tel.close(); rec.close()
        print("Mentve:", rec.path)


def cmd_parositas(ps5_ip):
    print("=== Párosítás a PS5-tel (csak egyszer kell) ===\n")
    print("1) Megnyitom a Sony bejelentkező oldalát a böngészőben. Jelentkezz be a PSN-fiókoddal.")
    print("   A végén egy üres oldal jön, a címsorban: remoteplay.dl.playstation.net/...redirect?code=...")
    input("   Enter = böngésző megnyitása ")
    webbrowser.open(LOGIN_URL)
    url = input("\n2) Másold ki a TELJES címet a böngésző címsorából, és illeszd be ide (jobb klikk): ").strip()
    try:
        acc = psn_account_id(url)
    except Exception as e:
        print("HIBA a fiókazonosító lekérésénél:", e)
        print("A kód csak pár percig érvényes – próbáld újra a bejelentkezéstől.")
        return
    print("   Fiókazonosító megvan. ✓ (A belépési tokent nem mentettem el.)")
    print("\n3) A PS5-ön: Beállítások > Rendszer > Távoli lejátszás > Eszköz csatlakoztatása")
    pin = input("   Írd be a PS5-ön látható 8 jegyű számot: ").strip().replace(" ", "")
    if not (pin.isdigit() and len(pin) == 8):
        print("A kódnak 8 számjegyből kell állnia."); return
    rp = load_rp()
    key = ctypes.create_string_buffer(16)
    morning = ctypes.create_string_buffer(16)
    print("   Párosítás...")
    r = rp.gt7rp_register(ps5_ip.encode(), base64.b64decode(acc), int(pin), key, morning)
    if r != 0:
        print("HIBA: a párosítás nem sikerült:", rp.gt7rp_last_log().decode(errors="replace"))
        return
    save_config({"ip": ps5_ip, "account_id": acc, "regist_key": key.raw.hex(), "morning": morning.raw.hex()})
    print("\n✓ Párosítva! A kulcsok itt vannak:", config_path())


def cmd_lista():
    print("Kísérletek:")
    for k, (title, _) in EXPERIMENTS.items():
        print(f"  {k:12s} {title}")
    print("  mind         az összes egymás után")


def menu():
    """Dupla kattintásos indításhoz: egyszerű menü, a PS5 IP-címét megjegyzi."""
    cfg = os.path.join(logs_folder(), "ps5_ip.txt")
    os.makedirs(logs_folder(), exist_ok=True)
    ip = open(cfg).read().strip() if os.path.exists(cfg) else ""
    print("=== GT7 robotpilóta ===")
    new = input(f"PS5 IP-címe [{ip}]: ").strip()
    if new:
        ip = new
        open(cfg, "w").write(ip)
    if not ip:
        print("IP-cím nélkül nem megy."); return
    paired = bool(load_config().get("regist_key"))
    print(f"\nPárosítva: {'igen' if paired else 'NEM – előbb a 4-es pont'}")
    print("1 = teszt (kapcsolat + kontrollerpróba)\n2 = figyelés és rögzítés\n3 = kísérlet\n4 = párosítás a PS5-tel")
    choice = input("Választás: ").strip()
    if choice == "1":
        cmd_teszt(ip)
    elif choice == "2":
        cmd_figyel(ip)
    elif choice == "3":
        cmd_lista()
        cmd_kiserlet(ip, input("Kísérlet neve: ").strip())
    elif choice == "4":
        cmd_parositas(ip)


def main(argv):
    if len(argv) < 2:
        menu()
        input("\nEnter = kilépés")
        return
    cmd = argv[1]
    if cmd == "lista":
        cmd_lista()
    elif cmd == "parositas" and len(argv) >= 3:
        cmd_parositas(argv[2])
    elif cmd == "teszt" and len(argv) >= 3:
        cmd_teszt(argv[2])
    elif cmd == "figyel" and len(argv) >= 3:
        cmd_figyel(argv[2])
    elif cmd == "kiserlet" and len(argv) >= 4:
        cmd_kiserlet(argv[2], argv[3])
    else:
        print(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv)
    except KeyboardInterrupt:
        pass

# GT7 adatrögzítő

iPhone-app, amely a PS5-ön futó Gran Turismo 7 telemetriáját rögzíti, hogy az ismeretlen mezőket ki lehessen deríteni.

- Fogadás: UDP 33740, heartbeat a PS5 33739-es portjára (A, B, C vagy ~).
- Minden csomagot visszafejt (Salsa20, mindhárom ismert kulccsal), és nyersen elment `.gt7log` fájlba.
- A vissza nem fejthető csomagokat is elmenti (pl. ha a C típus más kulcsot használ).
- Irányított kísérletek: hangosan felolvassa a teendőt, és jelölést tesz a felvételbe.
- A felvételek a Fájlok appban: *Saját iPhone → GT7 Rögzítő*, vagy a megosztás gombbal küldhetők.

Elemzés: `tools/gt7log.py` (a fájlformátum leírása is ott van).

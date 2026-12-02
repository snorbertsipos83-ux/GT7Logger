# GT7 robotpilóta (Windows)

Saját Remote Play kapcsolattal (gt7rp.dll, a nyílt forrású chiaki-ng könyvtárra építve) vezeti az autót, közben olvassa és rögzíti a GT7 telemetriát. Nem kell hozzá Pylux, sem virtuális kontroller-illesztőprogram.

## Adatvédelem
- A PSN-bejelentkezés a Sony saját oldalán történik, a böngésződben.
- A program a bejelentkezés után kapott egyszer használatos kódból **csak a fiókazonosítót** kéri le közvetlenül a Sonytól; a belépési tokent nem menti el, és sehova máshova nem küldi.
- A párosítás kulcsai a gépeden maradnak: `Dokumentumok\GT7Pilot\ps5.json`.

## Használat
1. A gép és a PS5 legyen ugyanazon az otthoni hálózaton. A Pylux / PS Remote Play legyen bezárva.
2. `gt7pilot.exe` → PS5 IP-címe → **4 = párosítás** (csak egyszer).
3. GT7: Time Trial, hosszú egyenes (pl. Special Stage Route X).
4. **1 = teszt**, utána **3 = kísérlet**.

**Vészleállítás: ESC.** Csak egyjátékos módban használd, online soha.

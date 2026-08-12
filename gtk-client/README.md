# LocalSend GTK

Nem hivatalos, natív **GTK4 / libadwaita** kliens a [LocalSend](https://localsend.org)
protokollhoz (v2.1) Linuxra. Python 3-ban íródott, a hivatalos Rust `core`
csomag (`packages/core`) és a Flutter app forrása alapján implementálja a
protokollt (UDP multicast discovery + HTTPS REST API), teljesen kompatibilis
a hivatalos LocalSend kliensekkel (Android/iOS/Windows/macOS/Linux/Web).

## Funkciók

- Eszközfelismerés a helyi hálózaton UDP multicast broadcasttal (224.0.0.167:53317)
- Fájlok küldése/fogadása (több fájl egyszerre, drag & drop egy eszköz csempéjére)
- Szöveges üzenetek küldése
- Jóváhagyás/elutasítás bejövő átvitelnél, "gyors mentés" (automatikus elfogadás) opció
- PIN-védelem a fogadáshoz
- HTTPS (önaláírt tanúsítvánnyal) vagy egyszerű HTTP mód
- Kedvenc eszközök, előzmények (fogadott fájlok naplója)
- Sötét/világos/rendszer téma
- Futtatás a tálcán (bezáráskor csak elrejtőzik) + indítás a rendszerrel, rejtve
  (Beállítások → Indítás — lásd [Tálcaikon és automatikus indítás](#tálcaikon-és-automatikus-indítás))

Amit (egyelőre) **nem** tartalmaz a hivatalos apphoz képest: internetes
(WebRTC) küldés, QR-kódos párosítás, Nautilus "Megosztás LocalSenddel"
kontextusmenü-bővítmény, teljes körű fordítások.

## Futtatás forrásból

Függőségek (Ubuntu / Debian alapú rendszereken):

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 python3-cryptography
```

Futtatás:

```sh
cd gtk-client
python3 -m localsend_gtk
```

## Telepítés

### .deb csomag

```sh
cd gtk-client
bash packaging/build-deb.sh
sudo apt install ./dist/localsend-gtk_0.1.0_all.deb
```

A csomag tiszta Python forrást telepít a `/usr/share/localsend-gtk` alá, és
egy `/usr/bin/localsend-gtk` indítószkriptet ad hozzá. A GTK4/libadwaita/
PyGObject függőségeket az apt oldja fel — ahogy egy natív GTK alkalmazásnál
lennie is kell (soha nem csomagoljuk be magát a GTK-t).

### AppImage

```sh
cd gtk-client
bash packaging/build-appimage.sh
chmod +x dist/LocalSend-GTK-0.1.0-x86_64.AppImage
./dist/LocalSend-GTK-0.1.0-x86_64.AppImage
```

Az AppImage csak az alkalmazás saját Python forráskódját csomagolja be — a
GTK4/libadwaita/PyGObject natív stacket **nem**, mert ezek megbízható
statikus becsomagolása (megfelelő grafikus/display integrációval) külön,
nagy projekt lenne. Ha hiányoznak, az AppImage induláskor egyértelmű
hibaüzenetet ír ki a telepítendő csomagokkal együtt. Ubuntu 22.04+ / a
legtöbb modern disztribúció alapból tartalmazza ezeket GNOME-mal.

## Tálcaikon és automatikus indítás

Beállítások → **Indítás** oldalon két kapcsoló van:

- **Futtatás a tálcán** — bekapcsolva az ablak bezárása (X gomb) nem lépteti
  ki az appot, csak elrejti; a tálcaikonra kattintva (Megnyitás/elrejtés) vagy
  a `localsend-gtk` újraindításával hozható vissza. Az átvitelek a háttérben
  is folytatódnak, míg az ablak el van rejtve.
- **Indítás a rendszerrel** — bejelentkezéskor automatikusan elindul, rejtve
  (`~/.config/autostart/org.localsend.gtk.desktop` bejegyzést hoz létre).
  Csak akkor kapcsolható be, ha a tálca funkció is aktív.

Függőség a tálcaikonhoz: `gir1.2-ayatanaappindicator3-0.1` és `gir1.2-gtk-3.0`
(a `.deb` ezeket "Recommends"-ként ajánlja, tehát sima `apt install`-lal
automatikusan feltelepülnek; az AppImage-hez kézzel kell telepíteni):

```sh
sudo apt install gir1.2-ayatanaappindicator3-0.1 gir1.2-gtk-3.0
```

Ha ezek hiányoznak, az app enélkül is teljesen működik — csak a tálcaikon
nem jelenik meg (erről egy értesítés is jelez a felületen), a "Futtatás a
tálcán" bekapcsolása pedig ilyenkor is elrejti-tartja futva az appot, csak
visszahozni az ablakot csak az újraindítással (`localsend-gtk`) lehet.

*Miért külön folyamat?* A linuxos tálcaikon-protokollt (StatusNotifierItem)
csak a GTK3-alapú `AyatanaAppIndicator3` API-n keresztül lehet elérni, a
GObject-Introspection viszont egy folyamaton belül nem enged egyszerre GTK3-at
és GTK4-et betölteni. Emiatt a tálcaikon egy önálló, kicsi GTK3-as
segédfolyamatban (`tray_helper.py`) fut, ami a munkamenet D-Bus-on keresztül,
a fő alkalmazás saját `GAction`-jein (`toggle-window`, `quit`) keresztül
kommunikál a fő GTK4 ablakkal.

## Beállítások és adatok

- Konfiguráció: `~/.config/localsend-gtk/config.json`
- Önaláírt tanúsítvány: `~/.config/localsend-gtk/{cert,key}.pem`
- Előzmények: `~/.local/share/localsend-gtk/history.json`
- Alapértelmezett mentési mappa: `~/Downloads/LocalSend`

## Architektúra

```
localsend_gtk/
  constants.py          protokoll-konstansok (port, multicast csoport, ...)
  crypto_utils.py        önaláírt TLS tanúsítvány generálás/gyorsítótár
  identity.py             eszközidentitás (alias, fingerprint, ...)
  models.py                Device / FileItem / TransferSession adatmodellek
  net/
    discovery.py            UDP multicast announce + listener
    http_server.py           v2.1 REST API szerver (ThreadingHTTPServer)
    http_client.py           kimenő HTTP(S) hívások (küldéshez)
  transfer/manager.py       a hálózati réteg és a UI közötti koordinátor
  storage/                  beállítások, előzmények, XDG útvonalak
  ui/                        GTK4/libadwaita felület
```

A hálózati réteg szálakon fut (HTTP szerver kérésenként egy szálon, egy
szál a discovery-hez, egy-egy szál minden kimenő átvitelhez); a GTK felé
minden esemény `GLib.idle_add`-dal kerül át a fő szálra.

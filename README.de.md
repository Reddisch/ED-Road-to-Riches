# ED Road to Riches

**Deutsch** | [English](README.md)

Ein Begleitprogramm fürs Erkunden in **Elite Dangerous**: plant eine „Road to Riches“-Route mit
[Spansh](https://spansh.co.uk/riches), verfolgt deinen Fortschritt anhand der Journal-Dateien des Spiels,
hakt gescannte Planeten ab und legt das nächste System für die Galaxiekarte in die Zwischenablage. Ein
zweites, großes Fenster ist für VR gemacht – es wird mit dem
[ED Overlay Board](https://github.com/Reddisch/ED-Overlay-Board) ins Cockpit gespiegelt und lässt sich mit
Controllern, Handtracking oder dem Joystick bedienen.

> **Inoffizielles Tool.** Nicht mit Spansh oder Frontier Developments verbunden oder von ihnen unterstützt.
> Die Routen berechnet die Spansh-Website; bitte rücksichtsvoll nutzen (siehe
> [Spansh-Daten](#spansh-daten-und-datenschutz)).

![Hauptfenster mit laufender Route: Einstellungen links, Routenliste mit abgehakten Systemen und Körpern rechts](docs/screenshots/main_de.png)

> **Hinweis:** Dieses Programm wurde mit Hilfe von KI (Claude von Anthropic) erstellt – Code und Texte.

## Funktionen

- **Road-to-Riches-Routen von Spansh** mit allen Optionen der Spansh-Seite (Radius, Anzahl Systeme,
  Kartierungswert, Thargoiden-Raum, Rundreise, Ankunftsentfernung, Mindest-Scanwert)
- **Fortschritt aus den Journalen:** Ein Sprung in ein Routensystem markiert es als erreicht, Scans (oder
  DSS-Kartierung) haken Planeten ab, das nächste offene System kommt automatisch in die Zwischenablage
- **Überspringt, was du schon hast:** Ein Scan-Log aller gescannten / kartierten Planeten – beim ersten
  Start auch aus allen alten Journalen importiert – entfernt bekannte Körper aus neuen Routen
- **Route übersteht einen Neustart** und geht dort weiter, wo du aufgehört hast
- **VR-Fenster** mit großer Schrift und großen Knöpfen fürs ED Overlay Board: System antippen zum
  Kopieren, ◀ / ▶ für das nächste Ziel, Folgen-Modus
- **Joystick- und Tastatursteuerung** des VR-Fensters, solange du es ansiehst; Elite verliert dabei den
  Fokus und sieht dieselben Knöpfe nicht. Eine Tastenkombination holt Elite jederzeit wieder nach vorn
- **Ton**, wenn ein System kopiert wird
- Oberfläche auf **Deutsch und Englisch**, umschaltbar im Hauptfenster
- **CSV-Export** (öffnet sich direkt in Excel)
- Nur die Python-Standardbibliothek – keine Pakete zu installieren

## Voraussetzungen

- Windows 10 oder 11
- [Python](https://www.python.org/downloads/) 3.10 oder neuer (mit Tcl/Tk, im normalen Installer enthalten)
- Elite Dangerous (die Journale werden aus `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous`
  gelesen)
- Für VR: [ED Overlay Board](https://github.com/Reddisch/ED-Overlay-Board) – ab Version
  [0.5.0](https://github.com/Reddisch/ED-Overlay-Board/releases) für die Joystick-Steuerung
  (es meldet, welches Fenster du gerade ansiehst).

## Start

Repository herunterladen (*Code → Download ZIP*) oder klonen, dann:

```powershell
python app.py          # nur Hauptfenster
python app.py --vr     # Hauptfenster + VR-Fenster
```

`start_vr.bat` startet beide Fenster ohne Konsolenfenster (`pythonw app.py --vr`).

## Hauptfenster

1. **Startsystem** eingeben (oder **◎ AUS DEM SPIEL**: aktuelles System und Sprungreichweite des Schiffs aus
   den Journalen) und die **Sprungreichweite**. *System folgen* hält das Startfeld auf dem System, in dem du
   gerade bist.
2. Bei Bedarf die Suchoptionen anpassen und **ROUTE BERECHNEN** wählen. Spansh braucht ein paar Sekunden bis
   etwa eine Minute.
3. Die **Routenübersicht** zeigt jedes System mit seinen Körpern, Typ, Terraforming, Entfernung zum
   Ankunftsstern und Scan- / Kartierungswert. Ein Klick auf ein System (oder einen Körper) **kopiert den
   Systemnamen** – in der Galaxiekarte: Suche anklicken, Strg+V, Enter.

| Option | Bedeutung |
| --- | --- |
| Ziel (optional) | Route in der Nähe dieses Systems beenden |
| Sprungreichweite LJ | maximale Sprungreichweite deines Schiffs |
| Suchradius LJ | wie weit Systeme von der direkten Linie entfernt sein dürfen |
| Max. Systeme | Anzahl Systeme in der Route |
| Max. Ankunft LS | Körper weiter weg vom Ankunftsstern ignorieren |
| Min. Scanwert CR | nur Körper, die mindestens so viel wert sind |
| Kartierungswert verwenden (DSS) | Körper nach Kartierungswert bewerten (und abhaken) |
| Thargoiden-Raum meiden / Rundreise zurück zum Start | wie bei Spansh |
| Ton beim Kopieren eines Systems | kurzer Ton bei jedem Kopieren |

Zahlenfelder akzeptieren `65,5` und `65.5`. Entfernungen sind ganze Lichtsekunden, Credits haben `.` als
Tausendertrennzeichen. **CSV EXPORTIEREN** speichert die Route (`;`-getrennt, für Excel); **ROUTE LÖSCHEN**
verwirft sie samt Fortschritt.

### Fortschritt

Die App liest ständig die neueste Journal-Datei mit. Ein Sprung in ein Routensystem markiert es als erreicht
(◉) und kopiert das nächste offene System. Ein Körper wird nach einem `Scan` abgehakt (✓) – oder mit
*Kartierungswert verwenden* nach der DSS-Kartierung. Ein System ist erledigt, wenn alle seine Routenkörper
abgehakt sind; Systeme ohne Körper sind erledigt, sobald du dort bist. Es zählen nur Sprünge nach dem Planen
der Route – auch solche, während die App geschlossen war.

Kommt eine neue Route, werden Körper aus dem Scan-Log entfernt, und Systeme ohne neue Körper fallen weg
(ihre Sprünge werden dem nächsten Halt zugerechnet).

## VR-Fenster

![VR-Fenster: nächstes Ziel mit Wert und Sprüngen, Routenliste und Körper, große Schaltflächen für VR](docs/screenshots/vr_de.png)

**VR-FENSTER** im Hauptfenster (oder `--vr`) öffnet ein zweites Fenster mit dem Titel **Road to Riches VR**,
mit großer Schrift und großen Knöpfen, gemacht zum Spiegeln in VR. Meldungen erscheinen im Fenster selbst
statt in Dialogen. Es arbeitet die am Desktop geplante Route ab:

- **◀ / ▶** – vorheriges / nächstes Ziel, wird in die Zwischenablage kopiert
- **System antippen** in der Liste – kopiert nur den Namen (das Ziel bleibt)
- **◎ AUS DEM SPIEL** – aktuelles System aus den Journalen
- **FOLGEN** – das Startfeld folgt deinen Sprüngen

Die Karte oben zeigt das Ziel mit verbleibenden Körpern, Scan- und Kartierungswert und Sprüngen; die Liste
rechts seine Körper.

### ED Overlay Board einrichten

Im ED Overlay Board ein Fenster anlegen (in den Einstellungen oder in der `config.json`):

```json
{
  "name": "Road to Riches",
  "type": "window",
  "titleContains": "Road to Riches VR",
  "hideTitleBar": true,
  "forwardClicks": true,
  "dragScroll": true,
  "position": [0.0, -0.1, -0.7],
  "rotation": [-15.0, 0.0, 0.0],
  "width": 0.6
}
```

Das VR-Fenster hält sich *immer im Vordergrund* des Desktops, ohne den Fokus zu nehmen – Tk nimmt Klicks nur
dort an, wo sein Fenster wirklich sichtbar ist. Nicht minimieren: Windows kann minimierte Fenster nicht
aufnehmen.

### Joystick und Tastatur

Solange du das VR-Fenster in VR ansiehst, lässt es sich mit dem Joystick bedienen. Der blaue Fokus liegt auf
einem von drei Plätzen: der **Routenliste**, **◎ AUS DEM SPIEL** oder **FOLGEN**.

| Eingabe (Standard) | Aktion |
| --- | --- |
| Hat hoch / runter | in der Liste blättern (der Fokus springt auf die Liste) – es wird nichts kopiert |
| Hat links / rechts | Fokus zwischen Liste, AUS DEM SPIEL und FOLGEN wechseln |
| Trigger (Knopf 1) | auf der Liste: markiertes System kopieren; auf einem Knopf: nur diesen drücken |
| ELITE FOKUSSIEREN (nicht belegt) | Elite-Fenster nach vorn holen – jederzeit, auch ohne VR-Fenster |

**JOYSTICK** im Hauptfenster öffnet den Dialog zum Ändern: **LERNEN** nimmt einen Joystick-Knopf, eine
Hat-Richtung oder eine **Tastenkombination** (z. B. Strg+Alt+E). Dort stellst du auch den Fensternamen im ED
Overlay Board ein (leer = jeder Name, der „riches“ enthält).

**Fokus:** Windows gibt Joystick-Eingaben an alle Programme, Elite ignoriert sie aber, solange es nicht den
Fokus hat. Mit *Elite währenddessen den Fokus nehmen* (standardmäßig an) holt sich die App den Fokus, wenn
du das VR-Fenster eine halbe Sekunde angesehen hast – das Fenster zeigt `◆ JOYSTICK · ELITE PAUSIERT` – und
gibt ihn 0,3 s nach dem Wegschauen zurück, ebenso beim Schließen des Fensters oder der App. Vorher
(`◇ JOYSTICK …`) tut der Joystick im Fenster nichts, damit keine Eingabe doppelt wirkt; ein kurzer Blick
nimmt Elite die Steuerung nicht weg. Solange das Fenster den Fokus hat, ignoriert Elite **alle** Eingaben,
auch den Schubregler – außerhalb des Supercruise daran denken. Ohne die Option sieht Elite die Knöpfe des
Fensters ebenfalls; dann im Spiel unbelegte Knöpfe verwenden.

Tasten werden systemweit gelesen, Elite sieht eine Tastenkombination also auch, solange es den Fokus hat.
Grenzen der Windows-Joystick-Schnittstelle: ein Hat und 32 Knöpfe pro Gerät; ein Hat, der sich als Knöpfe
meldet, funktioniert auch.

## Sprache

Die Oberfläche gibt es auf **Deutsch und Englisch**. Umgeschaltet wird mit **SPRACHE: DEUTSCH /
LANGUAGE: ENGLISH** oben im Hauptfenster – nur dort; VR-Fenster und Dialog folgen. Alles wird sofort neu
aufgebaut, Eingaben, Route und Fortschritt bleiben. Die Wahl wird gespeichert; beim ersten Start gilt die
Sprache von Windows. System-, Körper- und Planetentypnamen werden nicht übersetzt. Das VR-Fenster behält in
beiden Sprachen den Titel „Road to Riches VR“, daran findet es das ED Overlay Board.

## Ton

Bei jedem Kopieren eines Systemnamens spielt ein kurzer „Ziel erfasst“-Ton. Es ist die Datei
`copy_sound.wav` im Datenordner (wird beim ersten Mal erzeugt) – du kannst sie durch eine eigene `.wav`
ersetzen.

## Dateien

Datenordner `%USERPROFILE%\ED Road to Riches\`:

| Datei | Inhalt |
| --- | --- |
| `current_route.json` | aktive Route und Fortschritt (wird beim Start wiederhergestellt) |
| `scan_log.csv` | alle gescannten / kartierten Planeten (`;`-getrennt, öffnet sich in Excel) |
| `joystick.json` | Joystick- / Tastenbelegung und Fokus-Option |
| `copy_sound.wav` | der Kopier-Ton |

Formular, Ton-Option und Sprache stehen in `%USERPROFILE%\.ed_road_to_riches.json`.

## Spansh-Daten und Datenschutz

Die Routen berechnet [Spansh](https://spansh.co.uk), ein kostenloser Community-Dienst, den ein Freiwilliger
betreibt. Spansh hat keine veröffentlichte API; die App sendet dieselbe Anfrage wie die Road-to-Riches-Seite
der Website. Sie meldet sich nur bei Spansh, wenn du **ROUTE BERECHNEN** wählst (dann fragt sie alle 2
Sekunden nach dem Ergebnis, bis es fertig ist), und gibt sich als `ED-Road-to-Riches/<Version>` mit einem
Link zu diesem Projekt zu erkennen. Gesendet werden die Routeneinstellungen aus dem Formular – sonst nichts.
Journale, Scan-Log und alle Einstellungen bleiben auf deinem PC. Wenn dir die Routen gefallen, unterstütze
gern Spansh.

## Entwicklung

```text
app.py          Hauptfenster, VR-Fenster, Joystick-Dialog, Spansh-Abfrage, Journal-Auswertung
vr_input.py     Joystick (WinMM), Tastatur, Blick vom ED Overlay Board, Klick-Hook, Fokuswechsel
i18n.py         deutsche / englische Texte
test_*.py       Unit-Tests: python -m unittest
```

Das VR-Fenster liest Klicks direkt aus den Fensternachrichten seiner Knöpfe und der Liste (`ClickHook`): Das
ED Overlay Board schickt Klicks als gepostete Nachrichten, und Tk nimmt den Tastenzustand dafür von der
echten Maus – normale `tk.Button`s würden manche davon verpassen.

## Lizenz

[MIT](LICENSE). Elite Dangerous ist eine Marke von Frontier Developments plc. Dieses Projekt ist nicht mit
Frontier Developments oder Spansh verbunden.

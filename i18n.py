"""German / English user interface texts.

The English text is the key: `T("CLEAR ROUTE")` returns it unchanged in English and the German
translation in German. Texts with placeholders use str.format names:
`T("ROUTE NOT SAVED  —  {error}", error=e)`. A text without a translation is shown in English.
"""

from __future__ import annotations

import sys

LANGUAGES = ("de", "en")
_language = "en"


def set_language(language: str) -> None:
    global _language
    _language = language if language in LANGUAGES else "en"


def language() -> str:
    return _language


def system_language() -> str:
    """'de' if Windows runs in German, else 'en' (the default before the user picks one)."""
    if sys.platform == "win32":
        try:
            import ctypes

            if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x07:  # LANG_GERMAN
                return "de"
        except (AttributeError, OSError):
            pass
    return "en"


def T(text: str, **values: object) -> str:
    result = GERMAN.get(text, text) if _language == "de" else text
    return result.format(**values) if values else result


GERMAN = {
    # ------------------------------------------------------------------ main window
    "Road to Riches  ·  Exploration Planner": "Road to Riches  ·  Erkundungsplaner",
    "EXPLORATION ROUTE PLANNER  //  DATA: SPANSH": "ERKUNDUNGS-ROUTENPLANER  //  DATEN: SPANSH",
    "VR WINDOW": "VR-FENSTER",
    "LANGUAGE: ENGLISH": "SPRACHE: DEUTSCH",
    "READY  —  enter source system and jump range.": "BEREIT  —  Startsystem und Sprungreichweite eingeben.",
    "ROUTE SETTINGS": "ROUTENEINSTELLUNGEN",
    "SOURCE SYSTEM": "STARTSYSTEM",
    "◎ FROM GAME": "◎ AUS DEM SPIEL",
    "Follow current system": "System folgen",
    "DESTINATION  (OPTIONAL)": "ZIEL  (OPTIONAL)",
    "JUMP RANGE  LY": "SPRUNGREICHWEITE  LJ",
    "SEARCH RADIUS  LY": "SUCHRADIUS  LJ",
    "MAX. SYSTEMS": "MAX. SYSTEME",
    "MAX. ARRIVAL  LS": "MAX. ANKUNFT  LS",
    "MIN. SCAN VALUE  CR": "MIN. SCANWERT  CR",
    "Use mapping value (DSS)": "Kartierungswert verwenden (DSS)",
    "Avoid Thargoid space": "Thargoiden-Raum meiden",
    "Loop back to source": "Rundreise zurück zum Start",
    "Sound when a system is copied": "Ton beim Kopieren eines Systems",
    "CALCULATE ROUTE": "ROUTE BERECHNEN",
    "CALCULATING …": "BERECHNE …",
    "Distances are from the arrival star in light seconds (LS), as in the system map.":
        "Entfernungen ab dem Ankunftsstern in Lichtsekunden (LS), wie in der Systemkarte.",
    "ROUTE MANIFEST": "ROUTENÜBERSICHT",
    "EXPORT CSV": "CSV EXPORTIEREN",
    "EXPAND / COLLAPSE": "AUF- / ZUKLAPPEN",
    "CLEAR ROUTE": "ROUTE LÖSCHEN",
    "SYSTEMS": "SYSTEME",
    "BODIES": "KÖRPER",
    "JUMPS": "SPRÜNGE",
    "SCAN VALUE": "SCANWERT",
    "MAPPING VALUE": "KARTIERUNGSWERT",
    "SYSTEM / BODY": "SYSTEM / KÖRPER",
    "TYPE": "TYP",
    "TERRAFORM": "TERRAFORM.",
    "DIST. TO ARRIVAL": "ENTF. ZUR ANKUNFT",
    "MAPPED (DSS)": "KARTIERT (DSS)",
    "No route plotted": "Keine Route geplant",
    "Calculate a route to see results here.": "Berechne eine Route, um hier Ergebnisse zu sehen.",
    "{n} bodies": "{n} Körper",
    "no bodies to scan": "keine Körper zu scannen",
    "YES": "JA",
    "NO": "NEIN",
    "Yes": "Ja",
    "No": "Nein",
    # ------------------------------------------------------------------ status line
    "JOYSTICK SETTINGS NOT SAVED  —  {error}": "JOYSTICK-EINSTELLUNGEN NICHT GESPEICHERT  —  {error}",
    "ELITE HAS THE FOCUS  —  joystick and keyboard go to the game":
        "ELITE HAT DEN FOKUS  —  Joystick und Tastatur gehen an das Spiel",
    "FOCUS ELITE  —  Elite Dangerous is not running": "ELITE FOKUSSIEREN  —  Elite Dangerous läuft nicht",
    "FOCUS ELITE  —  Windows refused the focus change, click into the game":
        "ELITE FOKUSSIEREN  —  Windows hat den Fokuswechsel abgelehnt, bitte ins Spiel klicken",
    "PLOTTING ROUTE  —  contacting Spansh …": "ROUTE WIRD GEPLANT  —  verbinde mit Spansh …",
    "CURRENT SYSTEM  —  {system}": "AKTUELLES SYSTEM  —  {system}",
    "  //  {ship}: {range} LY max. jump range": "  //  {ship}: {range} LJ max. Sprungreichweite",
    "ship": "Schiff",
    "SCAN LOG NOT WRITTEN  —  {error}": "SCAN-LOG NICHT GESCHRIEBEN  —  {error}",
    "COPIED": "KOPIERT",
    "{reason}  —  {name}   //   Galaxy map: click search, Ctrl+V, Enter":
        "{reason}  —  {name}   //   Galaxiekarte: Suche anklicken, Strg+V, Enter",
    "ARRIVED {n}/{total}  //  NEXT COPIED": "ANGEKOMMEN {n}/{total}  //  NÄCHSTES KOPIERT",
    "ARRIVED {n}/{total}  —  {name}  //  TO SCAN: {todo}": "ANGEKOMMEN {n}/{total}  —  {name}  //  ZU SCANNEN: {todo}",
    "SYSTEM COMPLETE ✓  //  NEXT COPIED": "SYSTEM ERLEDIGT ✓  //  NÄCHSTES KOPIERT",
    "ROUTE COMPLETE  —  safe travels, Commander. o7": "ROUTE ABGESCHLOSSEN  —  gute Reise, Commander. o7",
    "ROUTE NOT SAVED  —  {error}": "ROUTE NICHT GESPEICHERT  —  {error}",
    "SCAN LOG CREATED  —  {n} planets imported from your journals":
        "SCAN-LOG ERSTELLT  —  {n} Planeten aus deinen Journalen importiert",
    "ROUTE RESTORED  —  stop {n} of {total}, continue where you left off":
        "ROUTE WIEDERHERGESTELLT  —  Halt {n} von {total}, weiter wo du aufgehört hast",
    "ROUTE CLEARED": "ROUTE GELÖSCHT",
    "  //  skipped {bodies} already scanned bodies ({systems} systems)":
        "  //  {bodies} bereits gescannte Körper übersprungen ({systems} Systeme)",
    "ROUTE READY  —  click a system to copy it for the galaxy map{skipped}":
        "ROUTE BEREIT  —  System anklicken, um es für die Galaxiekarte zu kopieren{skipped}",
    "SETTING NOT SAVED  —  {error}": "EINSTELLUNG NICHT GESPEICHERT  —  {error}",
    "CSV EXPORTED  —  {path}": "CSV EXPORTIERT  —  {path}",
    # ------------------------------------------------------------------ dialogs / messages
    "Invalid route settings": "Ungültige Routeneinstellungen",
    "No journal data": "Keine Journaldaten",
    "No current system found in the Elite Dangerous journals.\n\nExpected folder:\n{folder}":
        "Kein aktuelles System in den Journalen von Elite Dangerous gefunden.\n\nErwarteter Ordner:\n{folder}",
    "Clear route": "Route löschen",
    "Discard the current route and its progress?": "Aktuelle Route und ihren Fortschritt verwerfen?",
    "Spansh route error": "Spansh-Routenfehler",
    "Invalid route response": "Ungültige Routenantwort",
    "No route stops": "Keine Routenhalte",
    "Spansh returned no route stops. Try a larger search radius or a lower minimum scan value.":
        "Spansh hat keine Routenhalte geliefert. Versuche einen größeren Suchradius oder einen niedrigeren "
        "Mindest-Scanwert.",
    "Settings not saved": "Einstellungen nicht gespeichert",
    "Could not save your settings: {error}": "Die Einstellungen konnten nicht gespeichert werden: {error}",
    "Settings not loaded": "Einstellungen nicht geladen",
    "Could not read saved settings: {error}": "Die gespeicherten Einstellungen konnten nicht gelesen werden: {error}",
    "The saved settings file has an invalid format.": "Die gespeicherte Einstellungsdatei hat ein ungültiges Format.",
    "Export route as CSV": "Route als CSV exportieren",
    "CSV file": "CSV-Datei",
    "Export failed": "Export fehlgeschlagen",
    "Could not write the CSV file: {error}": "Die CSV-Datei konnte nicht geschrieben werden: {error}",
    # CSV columns
    "System": "System",
    "Body": "Körper",
    "Subtype": "Typ",
    "Terraformable": "Terraformbar",
    "Distance (LS)": "Entfernung (LS)",
    "Scan value (CR)": "Scanwert (CR)",
    "Mapping value (CR)": "Kartierungswert (CR)",
    "Jumps": "Sprünge",
    # ------------------------------------------------------------------ errors
    "Jump range and search radius must be finite numbers.": "Sprungreichweite und Suchradius müssen gültige Zahlen sein.",
    "Enter a source system.": "Bitte ein Startsystem eingeben.",
    "Jump range and search radius must be greater than zero.": "Sprungreichweite und Suchradius müssen größer als null sein.",
    "Maximum systems must be at least 1.": "Max. Systeme muss mindestens 1 sein.",
    "Arrival distance and scan value cannot be negative.": "Ankunftsentfernung und Scanwert dürfen nicht negativ sein.",
    "Check that all numeric settings contain valid numbers.": "Bitte prüfen, ob alle Zahlenfelder gültige Zahlen enthalten.",
    "Spansh returned a route without a result list.": "Spansh hat eine Route ohne Ergebnisliste geliefert.",
    "Spansh returned a response that was not valid JSON.": "Spansh hat eine Antwort geliefert, die kein gültiges JSON ist.",
    "Spansh returned an unexpected response.": "Spansh hat eine unerwartete Antwort geliefert.",
    "Spansh responded with HTTP {code}: {detail}": "Spansh antwortete mit HTTP {code}: {detail}",
    "Spansh responded with HTTP {code}.": "Spansh antwortete mit HTTP {code}.",
    "Could not connect to Spansh: {reason}": "Keine Verbindung zu Spansh: {reason}",
    "Spansh did not respond before the request timed out.": "Spansh hat nicht rechtzeitig geantwortet (Zeitüberschreitung).",
    "Spansh did not return a route job ID.": "Spansh hat keine Auftragsnummer für die Route geliefert.",
    "Could not retrieve route results: {reason}": "Die Routenergebnisse konnten nicht abgerufen werden: {reason}",
    "Timed out while retrieving route results.": "Zeitüberschreitung beim Abrufen der Routenergebnisse.",
    "Spansh could not calculate this route.": "Spansh konnte diese Route nicht berechnen.",
    "Route calculation failed.": "Die Routenberechnung ist fehlgeschlagen.",
    "Route calculation timed out. Try again with a smaller search radius or system limit.":
        "Zeitüberschreitung bei der Routenberechnung. Versuche es mit kleinerem Suchradius oder weniger Systemen.",
    # ------------------------------------------------------------------ joystick & keys dialog
    "Joystick & keys": "Joystick & Tasten",
    "JOYSTICK FOR THE VR WINDOW": "JOYSTICK FÜR DAS VR-FENSTER",
    "Control the VR window with the joystick while looking at it":
        "VR-Fenster mit dem Joystick steuern, solange du es ansiehst",
    "Take the focus from Elite meanwhile (Elite then ignores the joystick)":
        "Elite währenddessen den Fokus nehmen (Elite ignoriert dann den Joystick)",
    "UP  (previous system)": "HOCH  (vorheriges System)",
    "DOWN  (next system)": "RUNTER  (nächstes System)",
    "LEFT  (previous place)": "LINKS  (vorheriger Platz)",
    "RIGHT  (next place)": "RECHTS  (nächster Platz)",
    "SELECT  (copy / press)": "AUSWAHL  (kopieren / drücken)",
    "FOCUS ELITE  (any time)": "ELITE FOKUSSIEREN  (jederzeit)",
    "UP": "HOCH",
    "DOWN": "RUNTER",
    "LEFT": "LINKS",
    "RIGHT": "RECHTS",
    "SELECT": "AUSWAHL",
    "FOCUS ELITE": "ELITE FOKUSSIEREN",
    "LEARN": "LERNEN",
    "CLEAR": "LÖSCHEN",
    "WINDOW NAME IN ED OVERLAY BOARD": "FENSTERNAME IM ED OVERLAY BOARD",
    'empty = any overlay window whose name contains "riches"': "leer = jedes Overlay-Fenster, dessen Name „riches“ enthält",
    "Windows gives joystick input to every program, but Elite ignores it while it does not have the\n"
    "focus. With \"take the focus\" on, looking at the VR window for half a second takes it (the joystick\n"
    "only works here from then on), looking away gives it back. Without it, Elite sees these inputs too.\n"
    "FOCUS ELITE works any time (also without the VR window): it brings Elite to the front, e.g. when\n"
    "another program took the focus. LEARN also takes a key combination (e.g. Ctrl+Alt+E) - the game\n"
    "sees those keys too while it has the focus. Max. 32 buttons per device; a hat that reports as\n"
    "buttons works too.":
        "Windows gibt Joystick-Eingaben an alle Programme, Elite ignoriert sie aber, solange es nicht den\n"
        "Fokus hat. Mit „Fokus nehmen“ holt sich das VR-Fenster den Fokus, wenn du es eine halbe Sekunde\n"
        "ansiehst (der Joystick wirkt dann nur hier), Wegschauen gibt ihn zurück. Ohne die Option sieht Elite\n"
        "diese Eingaben auch. ELITE FOKUSSIEREN wirkt jederzeit (auch ohne VR-Fenster): Es holt Elite nach\n"
        "vorn, z. B. wenn ein anderes Programm den Fokus hat. LERNEN nimmt auch eine Tastenkombination\n"
        "(z. B. Strg+Alt+E) – das Spiel sieht diese Tasten ebenfalls, solange es den Fokus hat. Max. 32 Knöpfe\n"
        "pro Gerät; ein Hat, der sich als Knöpfe meldet, geht auch.",
    "press a button / move the hat / press the keys now …": "jetzt Knopf drücken / Hat bewegen / Tasten drücken …",
    "— not set —": "— nicht belegt —",
    "{devices} joystick(s)   •   VR window: {gaze}   •   held: {held}":
        "{devices} Joystick(s)   •   VR-Fenster: {gaze}   •   gehalten: {held}",
    # gaze states (vr_input)
    "looking": "angesehen",
    "not looking": "nicht angesehen",
    "window not found": "Fenster nicht gefunden",
    "VR not running": "VR läuft nicht",
    # bindings (vr_input)
    "Button {n}": "Knopf {n}",
    "joystick {n}": "Joystick {n}",
    "keyboard": "Tastatur",
    "Ctrl": "Strg",
    "Shift": "Umschalt",
    "Space": "Leertaste",
    "Backspace": "Rücktaste",
    "Delete": "Entf",
    "Insert": "Einfg",
    "Home": "Pos1",
    "End": "Ende",
    "Page Up": "Bild auf",
    "Page Down": "Bild ab",
    "Left": "Links",
    "Right": "Rechts",
    "Up": "Hoch",
    "Down": "Runter",
    "Print": "Druck",
    "Caps Lock": "Feststell",
    "Num Lock": "Num",
    "Scroll Lock": "Rollen",
    "Pause": "Pause",
    # ------------------------------------------------------------------ VR window
    "ROUTE": "ROUTE",
    "VALUE": "WERT",
    "BODY": "KÖRPER",
    "DISTANCE": "ENTFERNUNG",
    "◆ JOYSTICK  ·  ELITE PAUSED": "◆ JOYSTICK  ·  ELITE PAUSIERT",
    "JOYSTICK: look here": "JOYSTICK: hierher schauen",
    "FOLLOW: ON": "FOLGEN: AN",
    "FOLLOW: OFF": "FOLGEN: AUS",
    "TARGET {n}/{total} COPIED": "ZIEL {n}/{total} KOPIERT",
    "STOP {n}/{total} COPIED": "HALT {n}/{total} KOPIERT",
    "◉  current system unknown": "◉  aktuelles System unbekannt",
    "NO ROUTE": "KEINE ROUTE",
    "Plot a route on the desktop": "Route am Desktop planen",
    "CALCULATE ROUTE in the main window - it shows up here.": "ROUTE BERECHNEN im Hauptfenster – sie erscheint dann hier.",
    "COMPLETE ✓": "ERLEDIGT ✓",
    "SCAN HERE": "HIER SCANNEN",
    "NEXT TARGET": "NÄCHSTES ZIEL",
    "TARGET": "ZIEL",
    "   •   {n} jump": "   •   {n} Sprung",
    "   •   {n} jumps": "   •   {n} Sprünge",
    "{left} of {total} bodies left": "{left} von {total} Körpern übrig",
    "{count}   •   scan {scan}   •   mapped {mapped}{jumps}": "{count}   •   Scan {scan}   •   kartiert {mapped}{jumps}",
}

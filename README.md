# SGE MatchCenter

Das statische MatchCenter läuft auf GitHub Pages. Auf der Startseite lassen sich Liga und Begegnung auswählen. Unterstützt werden die Hauptrunden der 1. Bundesliga Frauen und Männer, die Sparda 2. Liga Pro sowie die 2. Bundesliga Nord und Süd bei Frauen und Männern. Die Daten stammen aus der jeweils im offiziellen VBL-Spielplan veröffentlichten Saison.

Unter „Meine Liga“ und „Meine Mannschaft“ wählst du zuerst eine Liga und dann eines ihrer Teams. Der Browser speichert die Auswahl lokal. Voreingestellt sind die Damen 1 von SG Erfurt electronic. Die Startseite zeigt das nächste Spiel sowie die kommenden und vergangenen Spiele der ausgewählten Mannschaft. Die weiteren Bundesliga-Spiele der Frauen und Männer lassen sich getrennt auswählen. Spiel-ID, offizieller Ticker und eindeutig zugeordnetes Dyn-YouTube-Video öffnen dieselbe Begegnung. Ein bestätigter Stream öffnet separat.

Der mitgelieferte Volley.de-Abgleich ergänzt bei Bedarf Tabelle und Ergebnisse der 2. Bundesliga Frauen Süd für 2026/27. Quelle und Stand stehen im Briefing. Der Vergleichsdatensatz wurde am 18.12.2026 geprüft und hat den Quellenstand 13.12.2026. Der lokale Test simuliert den Ausfall der Aufstellungsdaten. Bei fehlender Verbindung oder ausbleibender Bestätigung zeigt das Match Center die für die Partie gespeicherte Aufstellung mit Zeitangabe, soweit verfügbar.

Ein offizieller VBL-Spiellink reicht aus, sobald seine UUID zugeordnet werden konnte. Für archivierte Begegnungen enthält der offizielle Spielplan die Zuordnung im SAMS-Spielbericht-Link. Bei weiteren Begegnungen nutzt die Datenerfassung die im öffentlichen VBL-Ticker veröffentlichte UUID und gleicht beide offiziellen Team-IDs sowie den Spieltermin ab. Solange eine eindeutige Zuordnung fehlt, lässt sich die Begegnung im offiziellen Spielplan öffnen.

Der Workflow lädt täglich um 07:17 und 17:17 Uhr UTC Spielpläne und Tabellen. Trainerteams und Vereinsanschriften kommen aus den offiziellen Mannschaftsprofilen. Er prüft Siege und Spielzahlen gegen die offiziellen Endergebnisse. Bei Problemen bleibt der zuletzt bestätigte Stand der betroffenen Liga erhalten. Das Briefing wählt pro Liga den neuesten Datenstand aus Pages, GitHub und der lokalen Browser-Kopie. Nach dem ersten erfolgreichen Aufruf sind die Oberfläche und der letzte Datenstand auch offline abrufbar.

Bei HTTP 403, HTTP 429, Server- oder Netzwerkfehlern mit vorhandenem Ligastand erscheint der Ausfall im Briefing und in der Laufzusammenfassung. Wiederholte gleichartige Fehler ändern weder den Ligazeitstempel noch den Beginn des Ausfalls. Ein fehlender Basisdatensatz oder ein ungültiges Datenformat bleibt ein Workflowfehler. Der separat geladene offizielle Ticker kann bestätigte Live-Ereignisse für zugeordnete Begegnungen ergänzen. Seine Daten ersetzen keine VBL-Ligatabelle. Die automatisierten Programmtests verwenden lokale Daten.

Der Spieltagskader-Workflow hat seinen eigenen unveränderten Zeitplan.

Tabellenwerte beziehen sich auf den angezeigten Datenabruf. Die letzten und nächsten Spiele beziehen sich auf den gewählten Spieltermin. Bei verfügbarer OSRM-Straßenroute zeigt das Briefing Kilometer und ungefähre Fahrzeit. Andernfalls zeigt es die gekennzeichnete Luftlinie.

Die Startseite zeigt links die Auswahl und rechts alle heutigen Spiele sämtlicher Ligen, sortiert nach laufend, später und beendet. Der Status stammt aus unseren eigenen Abrufen und nennt deshalb seine Uhrzeit. „Müsste laufen“ heißt: Der Anpfiff ist vorbei, der Beginn aber noch nicht gemeldet.

Im Spiel steht links das Spielfeld aus dem offiziellen VBL-Ticker, darunter die Heimbank links und die Gastbank rechts. Rechts bleibt der blaue Spielstand fest stehen. Darunter wechseln die Reiter „Kader“, „Form“, „Teams“, „Fakten“, „Spiel“ und „Notizen“ den Inhalt. Jeder Reiter passt seine Schriftgröße an, damit auf dem iPad nichts gescrollt werden muss. Der zuletzt gewählte Reiter bleibt im Browser gespeichert. Feld, Bänke und Spielstand sind Ausschnitte des VBL-Tickers und empfangen ihre Live-Daten direkt von dort. „Vollbild“ vergrößert das Feld. Die URL speichert Begegnung und Vollbildansicht.

Die Seite kann die Maße im eingebetteten Ticker nicht auslesen. Jeder neue Satz verschiebt das Feld dort um eine Zeile. `tickerLayout()` in `match-data.js` lässt deshalb Platz für alle Sätze, die seit der letzten eigenen Bestätigung begonnen haben können, und für Bankreihen, die bei langen Namen früher umbrechen. Die Tasten „Satz 1–5“ richten den Ausschnitt nach Beginn des jeweiligen Satzes genau aus. Danach wächst der Platz wieder mit der Zeit mit. Ein erneuter Tipp auf den gewählten Satz stellt die Automatik wieder her. Ohne gemeldeten Kader rechnet sie mit 7 bis 14 Spielern je Team.

Ab 75 Minuten vor Anpfiff lädt der Ticker von selbst, auch ohne eigene Bestätigung. Am Spieltag geht es mit „Ticker laden“ auch früher. „Sicherung“ wechselt zum zuletzt bestätigten Stand. Kader und Spielstatus holt `scripts/watch_matchday.sh`: Ein GitHub-Actions-Lauf bleibt bis zum letzten Spielende aktiv (höchstens knapp sechs Stunden, danach übernimmt der nächste) und fragt etwa minütlich ab. Der Stand liegt als einzelner, ersetzter Commit im Branch `live-data` und baut die Website nicht neu. Für DVV-Wettbewerbe und ältere Saisons gibt es derzeit keinen vollständigen Briefing-Datensatz.

Der Reiter „Form“ zeigt die letzten fünf abgeschlossenen Ligaspiele und die nächsten zwei Termine vor beziehungsweise nach der gewählten Partie. Fehlt ein Ergebnis im VBL-Spielplan, gilt der beendete Stand aus dem offiziellen Ticker. Er ist mit * gekennzeichnet. Die Tabelle wird nicht selbst berechnet und zeigt ihren Datenstand.

Das Briefing nennt je Mannschaft einen Namen aus der MVP-Spitze. Neue MVP-Werte werden nach erfolgreichem Abruf der vollständigen offiziellen Wertung übernommen. Unter Trainerteam erscheinen Trainer und Co-Trainer mit ihrer Rolle. Die Archivzuordnung verwendet nur exakt übereinstimmende Mannschaftsnamen. Der früheste Archivtreffer ist eine belegte Teilnahme.

Bei beendeten Spielen bleibt die gespeicherte Aufstellung verfügbar. Spieltagskader und Satzstände bleiben je Begegnung lokal im Browser. Ein offizieller Endstand hat Vorrang vor früheren Startmeldungen. Meldet SAMS nur das Spielende, steht dort „Beendet – Ergebnis noch nicht verfügbar“.

Erste Aufstiege sind mit Primärquellen in `team-briefing.js` erfasst. Wenn nur eine Archivteilnahme belegt ist, wird sie entsprechend bezeichnet.

`python scripts/youtube_streams.py --api` ordnet Videos des Dyn-Kanals über die offizielle YouTube Data API zu und schreibt `stream-data.json`. Kanal, Wettbewerb, Heim- und Gastmannschaft müssen übereinstimmen, der Sendestart darf höchstens 60 Minuten vom Anpfiff abweichen. Passen mehrere Videos, bietet das MatchCenter alle zur Auswahl an. Frühere Zuordnungen bleiben erhalten, solange das Video existiert. Bei Abruffehlern bleibt die Datei unverändert.

Der Workflow „Update official VBL data“ führt das nach jeder Spielplan-Aktualisierung aus. Dafür muss im Repository das Actions-Secret `YOUTUBE_API_KEY` hinterlegt sein: in der Google Cloud Console ein Projekt anlegen, die „YouTube Data API v3“ aktivieren, einen API-Schlüssel erstellen und ihn auf diese API beschränken. Dann in GitHub unter Settings → Secrets and variables → Actions eintragen. Ohne Schlüssel bleiben die Streamdaten unverändert.

Ohne `--api` liest das Skript das [öffentliche Kickscope-Programm](https://kickscope.org/amp?path=%2Flivestreams), eine Drittquelle, die nicht automatisch abgerufen wird. Ein bereits heruntergeladener Programmstand lässt sich mit `--capture DATEI` verarbeiten.

## Entwicklung

- Lokal starten mit `python -m http.server 8750`.
- Abhängigkeiten installieren mit `python -m pip install -r requirements.txt`.
- Daten abrufen mit `python scripts/update_league.py`. Nach Installation von Chromium mit `python -m playwright install --with-deps chromium webkit` ruft `python scripts/update_league.py --ticker` zusätzlich die öffentliche Ticker-Website im Browser ab.
- Prüfen mit `npm test`, `python -m unittest discover -s tests` und `python tests/browser_check.py`. Einzelne Browserprüfungen laufen mit `--browser chromium --only overview`.

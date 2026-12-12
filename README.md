# SGE MatchCenter

Das statische MatchCenter läuft auf GitHub Pages. Auf der Startseite lassen sich Liga und Begegnung auswählen. Unterstützt werden die Hauptrunden der 1. Bundesliga Frauen und Männer, die Sparda 2. Liga Pro sowie die 2. Bundesliga Nord und Süd bei Frauen und Männern. Die Daten stammen aus der jeweils im offiziellen VBL-Spielplan veröffentlichten Saison.

Ein offizieller VBL-Spiellink reicht aus, sobald seine UUID zugeordnet werden konnte. Für archivierte Begegnungen enthält der offizielle Spielplan die Zuordnung im SAMS-Spielbericht-Link. Bei weiteren Begegnungen nutzt die Datenerfassung die im öffentlichen VBL-Ticker veröffentlichte UUID und gleicht beide offiziellen Team-IDs sowie den Spieltermin ab. Solange eine eindeutige Zuordnung fehlt, lässt sich die Begegnung im offiziellen Spielplan öffnen.

Der Workflow lädt alle drei Stunden Spielpläne und Tabellen. Trainerteams und Vereinsanschriften kommen aus den offiziellen Mannschaftsprofilen. Er prüft Siege und Spielzahlen gegen die offiziellen Endergebnisse. Bei Problemen bleibt der zuletzt bestätigte Stand der betroffenen Liga erhalten. Das Briefing wählt pro Liga den neuesten Datenstand aus Pages, GitHub und der lokalen Browser-Kopie. Nach dem ersten erfolgreichen Aufruf sind die Oberfläche und der letzte Datenstand auch offline abrufbar.

Tabellen- und Saisonbilanzen beziehen sich auf den angezeigten Datenabruf. Die letzten und nächsten Spiele beziehen sich auf den gewählten Spieltermin. Die Entfernungen führen vom GeoNames-Referenzpunkt der offiziellen Vereins-PLZ zur offiziellen Hallenkoordinate. Bei fehlender PLZ-Koordinate wird ein eindeutig gefundener GeoNames-Ortsmittelpunkt separat gekennzeichnet. Bei verfügbarer OSRM-Straßenroute wird diese bevorzugt, sonst erscheint die gekennzeichnete Luftlinie.

Die linke Spalte öffnet bei eindeutiger Ticker-ID den offiziellen VBL-Live-Ticker. Der schmale Ausschnitt bietet den Reiter „Aufstellung“. Nach dem Wechsel in diesen Reiter zeigt der Ticker Spielfeld und Spielstand ohne Ereignisverlauf im sichtbaren Bereich. Der Ticker wird für das ganze Spielfeld an die verfügbare Fläche angepasst. Der Spieltagskader beginnt rechts über den Vergleichstabellen. „Vollbild“ blendet die rechte Spalte aus. Die URL speichert die Begegnung und die Vollbildansicht für das Neuladen. Die VBL-App startet nach dem Neuladen in ihrem eigenen Standardreiter. Die separate Spieltagsliste kann nach der SAMS-Kadermeldung unabhängig von der Startaufstellung erscheinen. Für Kader und Wechsel prüft GitHub Actions während der Spielzeiten die öffentliche VBL-Quelle im Zehn-Minuten-Rhythmus. Wenn ein aktualisierter Datensatz eintrifft, zeigt das Match Center neu gemeldete Wechsel mit Nummer, vollem Namen und Ereigniszeit an. Die Wechselmeldung kann sich durch GitHub Actions und GitHub Pages verzögern. Für DVV-Wettbewerbe und ältere Saisons gibt es derzeit keinen vollständigen Briefing-Datensatz.

Die linke Spalte zeigt Satz- und Punktestände, erfasste Auszeiten, Kapitänskennzeichen und Wechsel aus dem letzten bestätigten Stand. Neu eingetroffene Wechsel werden kurz eingeblendet. Das Briefing zeigt drei vergangene Spiele und zwei nächste Termine sowie die offizielle MVP-Wertung, veröffentlichte Kadergrößen und belegte Zweitliga-Abschlussplätze. Die Archivzuordnung verwendet nur exakt übereinstimmende Mannschaftsnamen. Der früheste Archivtreffer ist eine belegte Teilnahme.

Für Teams unterhalb der 1. Bundesliga liest der Collector die öffentlichen VBL-Spielerprofile. Die Kaderstationen werden wöchentlich aktualisiert. Ein Eintrag im Spielerprofil belegt die Kaderzugehörigkeit. Für die Einsatzzeile braucht es zusätzlich eine bestätigte Aufstellung oder einen Spielbericht. Erste Aufstiege sind mit Primärquellen in `team-briefing.js` erfasst. Wenn nur eine Archivteilnahme belegt ist, wird sie entsprechend bezeichnet.

Für die automatische YouTube-Zuordnung kann ein auf die YouTube Data API v3 beschränkter Google-Cloud-Schlüssel als GitHub-Actions-Secret `YOUTUBE_API_KEY` hinterlegt werden. Der Collector gleicht Titel und Sendezeit der öffentlichen Streams von Dyn Volleyball mit den VBL-Spielen ab. Eindeutig zugeordnete Streams sind im Briefing verlinkt.

## Entwicklung

- Lokal starten mit `python -m http.server 8750`.
- Abhängigkeiten installieren mit `python -m pip install -r requirements.txt`.
- Daten abrufen mit `python scripts/update_league.py`. Nach Installation von Chromium mit `python -m playwright install --with-deps chromium webkit` ruft `python scripts/update_league.py --ticker` zusätzlich die öffentliche Ticker-Website im Browser ab.
- Prüfen mit `npm test`, `python -m unittest discover -s tests` und `python tests/browser_check.py`.

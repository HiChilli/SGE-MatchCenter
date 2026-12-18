# SGE MatchCenter

Das statische MatchCenter läuft auf GitHub Pages. Auf der Startseite lassen sich Liga und Begegnung auswählen. Unterstützt werden die Hauptrunden der 1. Bundesliga Frauen und Männer, die Sparda 2. Liga Pro sowie die 2. Bundesliga Nord und Süd bei Frauen und Männern. Die Daten stammen aus der jeweils im offiziellen VBL-Spielplan veröffentlichten Saison.

Die Startseite schlägt das nächste Spiel der SG Erfurt electronic Damen 1 vor. Vergangene SGE-Spiele und die weiteren Bundesliga-Spiele der Frauen und Männer lassen sich getrennt auswählen. Spiel-ID, offizieller Ticker und eindeutig zugeordnetes Dyn-YouTube-Video öffnen dieselbe Begegnung. Ein bestätigter Stream öffnet separat.

Der mitgelieferte Volley.de-Abgleich ergänzt bei Bedarf Tabelle und Ergebnisse der 2. Bundesliga Frauen Süd für 2026/27. Quelle und Stand stehen im Briefing. Der Vergleichsdatensatz wurde am 18.12.2026 geprüft und hat den Quellenstand 13.12.2026. Der lokale Test simuliert den Ausfall der Aufstellungsdaten. Bei fehlender Verbindung oder ausbleibender Bestätigung zeigt das Match Center die für die Partie gespeicherte Aufstellung mit Zeitangabe, soweit verfügbar.

Ein offizieller VBL-Spiellink reicht aus, sobald seine UUID zugeordnet werden konnte. Für archivierte Begegnungen enthält der offizielle Spielplan die Zuordnung im SAMS-Spielbericht-Link. Bei weiteren Begegnungen nutzt die Datenerfassung die im öffentlichen VBL-Ticker veröffentlichte UUID und gleicht beide offiziellen Team-IDs sowie den Spieltermin ab. Solange eine eindeutige Zuordnung fehlt, lässt sich die Begegnung im offiziellen Spielplan öffnen.

Der Workflow lädt alle drei Stunden Spielpläne und Tabellen. Trainerteams und Vereinsanschriften kommen aus den offiziellen Mannschaftsprofilen. Er prüft Siege und Spielzahlen gegen die offiziellen Endergebnisse. Bei Problemen bleibt der zuletzt bestätigte Stand der betroffenen Liga erhalten. Das Briefing wählt pro Liga den neuesten Datenstand aus Pages, GitHub und der lokalen Browser-Kopie. Nach dem ersten erfolgreichen Aufruf sind die Oberfläche und der letzte Datenstand auch offline abrufbar.

Tabellen- und Saisonbilanzen beziehen sich auf den angezeigten Datenabruf. Die letzten und nächsten Spiele beziehen sich auf den gewählten Spieltermin. Die Entfernungen führen vom GeoNames-Referenzpunkt der offiziellen Vereins-PLZ zur offiziellen Hallenkoordinate. Bei fehlender PLZ-Koordinate wird ein eindeutig gefundener GeoNames-Ortsmittelpunkt separat gekennzeichnet. Bei verfügbarer OSRM-Straßenroute wird diese bevorzugt, sonst erscheint die gekennzeichnete Luftlinie.

Links steht die Aufstellung samt Spielfeld und beiden Spielerbänken aus dem offiziellen VBL-Ticker. Rechts steht der blaue Spielstand aus derselben Quelle, darunter der Spieltagskader und das Briefing. Die zwei Ausschnitte sind auf dieselbe Begegnung eingestellt und empfangen Live-Daten direkt von der VBL. „Vollbild“ vergrößert den Spielfeld-Ausschnitt. Die URL speichert die Begegnung und die Vollbildansicht für das Neuladen. Die VBL-App startet nach dem Neuladen in ihrem eigenen Standardreiter. Die separate Spieltagsliste kann nach der SAMS-Kadermeldung unabhängig von der Startaufstellung erscheinen. Für die Kader prüft GitHub Actions während der Spielzeiten regelmäßig die öffentliche VBL-Quelle. Änderungen erscheinen, sobald ein neuer Datensatz vorliegt. Für DVV-Wettbewerbe und ältere Saisons gibt es derzeit keinen vollständigen Briefing-Datensatz.

Das Briefing zeigt fünf vergangene Ligaspiele und zwei nächste Termine sowie die offizielle MVP-Wertung, veröffentlichte Kadergrößen und belegte Zweitliga-Abschlussplätze. Die Archivzuordnung verwendet nur exakt übereinstimmende Mannschaftsnamen. Der früheste Archivtreffer ist eine belegte Teilnahme.

Links stehen das eingebettete VBL-Spielfeld zwischen den Teamleisten und darunter die beiden Bank-Ausschnitte. Wenn die bestätigten Daten für die Position der Ausschnitte fehlen, zeigt das Match Center das zusammenhängende Originalfeld mit Bänken. Alle Ausschnitte behalten ihre Proportionen und bleiben beim Wischen an ihrem Platz. Die getrennten Bänke haben Platz für zwei Reihen. Rechts stehen der kompakte Spielstand, der gemeldete Spieltagskader und das Briefing. Spieltagskader und Satzstände bleiben je Begegnung lokal im Browser verfügbar. Ein offizieller Endstand hat im Briefing Vorrang vor früheren Startmeldungen. Meldet SAMS nur das Spielende, steht dort „Beendet – Ergebnis noch nicht verfügbar“. Das Trainerteam vom Spielbogen wird bei vorhandener SAMS-Meldung neben dem VBL-Teamprofil aufgeführt.

Für Teams unterhalb der 1. Bundesliga liest der Collector die öffentlichen VBL-Spielerprofile. Die Kaderstationen werden wöchentlich aktualisiert. Ein Eintrag im Spielerprofil belegt die Kaderzugehörigkeit. Für die Einsatzzeile braucht es zusätzlich eine bestätigte Aufstellung oder einen Spielbericht. Erste Aufstiege sind mit Primärquellen in `team-briefing.js` erfasst. Wenn nur eine Archivteilnahme belegt ist, wird sie entsprechend bezeichnet.

Für die automatische YouTube-Zuordnung kann ein auf die YouTube Data API v3 beschränkter Google-Cloud-Schlüssel als GitHub-Actions-Secret `YOUTUBE_API_KEY` hinterlegt werden. Der Collector gleicht Titel und Sendezeit der öffentlichen Streams von Dyn Volleyball mit den VBL-Spielen ab. Eindeutig zugeordnete Streams sind im Briefing verlinkt.

## Entwicklung

- Lokal starten mit `python -m http.server 8750`.
- Abhängigkeiten installieren mit `python -m pip install -r requirements.txt`.
- Daten abrufen mit `python scripts/update_league.py`. Nach Installation von Chromium mit `python -m playwright install --with-deps chromium webkit` ruft `python scripts/update_league.py --ticker` zusätzlich die öffentliche Ticker-Website im Browser ab.
- Prüfen mit `npm test`, `python -m unittest discover -s tests` und `python tests/browser_check.py`.

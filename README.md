# SGE MatchCenter

Das statische MatchCenter läuft auf GitHub Pages. Auf der Startseite lassen sich Liga und Begegnung auswählen. Unterstützt werden die Hauptrunden der 1. Bundesliga Frauen und Männer, die Sparda 2. Liga Pro sowie die 2. Bundesliga Nord und Süd bei Frauen und Männern. Die Daten stammen aus der jeweils im offiziellen VBL-Spielplan veröffentlichten Saison.

Unter „Meine Liga“ und „Meine Mannschaft“ wählst du zuerst eine Liga und dann eines ihrer Teams. Der Browser speichert die Auswahl lokal. Voreingestellt sind die Damen 1 von SG Erfurt electronic. Die Startseite zeigt das nächste Spiel sowie die kommenden und vergangenen Spiele der ausgewählten Mannschaft. Die weiteren Bundesliga-Spiele der Frauen und Männer lassen sich getrennt auswählen. Spiel-ID, offizieller Ticker und eindeutig zugeordnetes Dyn-YouTube-Video öffnen dieselbe Begegnung. Ein bestätigter Stream öffnet separat.

Der mitgelieferte Volley.de-Abgleich ergänzt bei Bedarf Tabelle und Ergebnisse der 2. Bundesliga Frauen Süd für 2026/27. Quelle und Stand stehen im Briefing. Der Vergleichsdatensatz wurde am 18.12.2026 geprüft und hat den Quellenstand 13.12.2026. Der lokale Test simuliert den Ausfall der Aufstellungsdaten. Bei fehlender Verbindung oder ausbleibender Bestätigung zeigt das Match Center die für die Partie gespeicherte Aufstellung mit Zeitangabe, soweit verfügbar.

Ein offizieller VBL-Spiellink reicht aus, sobald seine UUID zugeordnet werden konnte. Für archivierte Begegnungen enthält der offizielle Spielplan die Zuordnung im SAMS-Spielbericht-Link. Bei weiteren Begegnungen nutzt die Datenerfassung die im öffentlichen VBL-Ticker veröffentlichte UUID und gleicht beide offiziellen Team-IDs sowie den Spieltermin ab. Solange eine eindeutige Zuordnung fehlt, lässt sich die Begegnung im offiziellen Spielplan öffnen.

Der Workflow lädt täglich um 07:17 und 17:17 Uhr UTC Spielpläne und Tabellen. Trainerteams und Vereinsanschriften kommen aus den offiziellen Mannschaftsprofilen. Er prüft Siege und Spielzahlen gegen die offiziellen Endergebnisse. Bei Problemen bleibt der zuletzt bestätigte Stand der betroffenen Liga erhalten. Das Briefing wählt pro Liga den neuesten Datenstand aus Pages, GitHub und der lokalen Browser-Kopie. Nach dem ersten erfolgreichen Aufruf sind die Oberfläche und der letzte Datenstand auch offline abrufbar.

Bei HTTP 403, HTTP 429, Server- oder Netzwerkfehlern mit vorhandenem Ligastand erscheint der Ausfall im Briefing und in der Laufzusammenfassung. Wiederholte gleichartige Fehler ändern weder den Ligazeitstempel noch den Beginn des Ausfalls. Ein fehlender Basisdatensatz oder ein ungültiges Datenformat bleibt ein Workflowfehler. Der separat geladene offizielle Ticker kann bestätigte Live-Ereignisse für zugeordnete Begegnungen ergänzen. Seine Daten ersetzen keine VBL-Ligatabelle. Die automatisierten Programmtests verwenden lokale Daten.

Der Spieltagskader-Workflow hat seinen eigenen unveränderten Zeitplan.

Tabellenwerte beziehen sich auf den angezeigten Datenabruf. Die letzten und nächsten Spiele beziehen sich auf den gewählten Spieltermin. Bei verfügbarer OSRM-Straßenroute zeigt das Briefing Kilometer und ungefähre Fahrzeit. Andernfalls zeigt es die gekennzeichnete Luftlinie.

Links steht die Aufstellung samt Spielfeld und beiden Spielerbänken aus dem offiziellen VBL-Ticker. Rechts steht der blaue Spielstand aus derselben Quelle, darunter der Spieltagskader und das Briefing. Die zwei Ausschnitte sind auf dieselbe Begegnung eingestellt und empfangen Live-Daten direkt von der VBL. „Vollbild“ vergrößert den Spielfeld-Ausschnitt. Die URL speichert die Begegnung und die Vollbildansicht für das Neuladen. Die VBL-App startet nach dem Neuladen in ihrem eigenen Standardreiter. Die separate Spieltagsliste kann nach der SAMS-Kadermeldung unabhängig von der Startaufstellung erscheinen. Für die Kader prüft GitHub Actions während der Spielzeiten regelmäßig die öffentliche VBL-Quelle. Änderungen erscheinen, sobald ein neuer Datensatz vorliegt. Für DVV-Wettbewerbe und ältere Saisons gibt es derzeit keinen vollständigen Briefing-Datensatz.

Das Briefing zeigt drei vergangene Ligaspiele, zwei nächste Termine und je Mannschaft einen Namen aus der MVP-Spitze. Neue MVP-Werte werden nach erfolgreichem Abruf der vollständigen offiziellen Wertung übernommen. Unter Trainerteam erscheinen Trainer und Co-Trainer mit ihrer Rolle. Die Archivzuordnung verwendet nur exakt übereinstimmende Mannschaftsnamen. Der früheste Archivtreffer ist eine belegte Teilnahme.

Links stehen das eingebettete VBL-Spielfeld zwischen den Teamleisten und darunter die beiden Bank-Ausschnitte. Der Live-Ticker wird eingebettet, sobald die Detailansicht für die gewählte Partie bestätigt ist. Wenn die Position der Ausschnitte noch offen ist, zeigt das Match Center das zusammenhängende Originalfeld mit Bänken. Bei beendeten Spielen bleibt die gespeicherte Aufstellung verfügbar. Alle Ausschnitte behalten ihre Proportionen und bleiben beim Wischen an ihrem Platz. Die getrennten Bänke haben Platz für zwei Reihen. Rechts stehen der kompakte Spielstand, der gemeldete Spieltagskader und das Briefing. Spieltagskader und Satzstände bleiben je Begegnung lokal im Browser verfügbar. Ein offizieller Endstand hat im Briefing Vorrang vor früheren Startmeldungen. Meldet SAMS nur das Spielende, steht dort „Beendet – Ergebnis noch nicht verfügbar“. Das Trainerteam vom Spielbogen wird bei vorhandener SAMS-Meldung neben dem VBL-Teamprofil aufgeführt.

Erste Aufstiege sind mit Primärquellen in `team-briefing.js` erfasst. Wenn nur eine Archivteilnahme belegt ist, wird sie entsprechend bezeichnet.

`python scripts/youtube_streams.py` erzeugt `stream-data.json` aus dem VBL-Spielplan und dem [öffentlichen Kickscope-Programm](https://kickscope.org/amp?path=%2Flivestreams), das Sendungen mit dem Anbieter „Dyn Volleyball“ ausweist. Kickscope ist eine Drittquelle und stellt hier keine offiziellen VBL-Spiel-IDs bereit. Der Abgleich nutzt deshalb Wettbewerb, beide Mannschaften und Datum in Europe/Berlin mit einem Zeitfenster von höchstens 60 Minuten zum Anpfiff. Der Datensatz enthält Ankündigungen, bestätigte Altzuordnungen und den letzten erfolgreichen Abruf. Bei Abruffehlern bleibt er erhalten. Ein bereits regulär heruntergeladener Programmstand lässt sich mit `--capture DATEI` verarbeiten.

Für automatische Aktualisierungen muss ein autorisierter Lauf das Skript nach der Spielplan-Aktualisierung ausführen und `stream-data.json` gemeinsam mit der Website bereitstellen. Dafür muss die Quelle vom Runner erreichbar sein. Der bestehende Workflow veröffentlicht weiterhin den Spielplan. Die separate Streamdatei wird derzeit lokal erzeugt.

## Entwicklung

- Lokal starten mit `python -m http.server 8750`.
- Abhängigkeiten installieren mit `python -m pip install -r requirements.txt`.
- Daten abrufen mit `python scripts/update_league.py`. Nach Installation von Chromium mit `python -m playwright install --with-deps chromium webkit` ruft `python scripts/update_league.py --ticker` zusätzlich die öffentliche Ticker-Website im Browser ab.
- Prüfen mit `npm test`, `python -m unittest discover -s tests` und `python tests/browser_check.py`.

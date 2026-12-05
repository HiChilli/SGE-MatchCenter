# SGE MatchCenter

Das Kommentatorenpult für SG Erfurt electronic (Damen 1). Die rechte Seite nutzt
die offiziellen VBL-Seiten Tabelle, Saisonspielplan und Mannschaftsprofile, nicht
den SAMS-Liveticker. Der geplante GitHub-Workflow lädt die Saisonstatistik alle
drei Stunden und überprüft das Trainerteam täglich. Bei einem Fehler bleiben
bereits bestätigte Profile oder der vorherige Datensatz erhalten. Die Website
wählt den neueren gültigen Stand aus Pages und GitHub. Bei einem Ausfall beider
Dateiquellen dient der letzte im Browser gespeicherte Stand als Reserve. Ein
neuer Browser ohne Datensatz braucht zunächst eine erreichbare Dateiquelle.

Begegnungen lassen sich direkt im VBL-Spielplan auswählen. Wenn ein unbekannter
Ticker-Link ohne verfügbaren SAMS-Feed geöffnet wird, muss man ihn einmal dem
richtigen Spiel zuordnen. Das MatchCenter rät keine Zuordnung. Ohne Live-Feed
gibt es keine Live-Punkte oder bestätigte Live-Aufstellungen. Offizielle
Endergebnisse erscheinen, sobald die VBL sie veröffentlicht und der Datensatz
aktualisiert wurde. Entfernungen sind gerundete Luftlinien zwischen Ortsmitten,
keine Straßenentfernungen. Tabelle/Bilanzen beziehen sich auf den Datenstand,
die letzten und folgenden Begegnungen auf den ausgewählten Spieltermin.

Lokal starten: `python3 -m http.server 8750`.
Datensatz aktualisieren: `python3 scripts/update_league.py`.
Die Vereins- und Team-IDs sind an die laufende Saison gebunden.

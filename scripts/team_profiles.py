"""Public VBL club profiles, and approximate city-centre points (not routes)."""
TEAM_PAGE = ('https://www.volleyball-bundesliga.de/cms/home/2_bundesliga_frauen/'
             '2_bundesliga_frauen_sued/mannschaften.xhtml')
# Schedule alias: (VBL season team ID, display name, geographic city, lat, lng).
TEAMS = {
 'Altdorf': ('781345761', 'TV SUSPA Altdorf', 'Altdorf bei Nürnberg', 49.387, 11.358),
 'Bad Soden': ('781345586', 'TG Bad Soden', 'Bad Soden am Taunus', 50.144, 8.503),
 'Dingolfing': ('781345439', 'TV Dingolfing', 'Dingolfing', 48.629, 12.498),
 'Erfurt': ('781346192', 'SG Erfurt electronic', 'Erfurt', 50.979, 11.030),
 'Freisen': ('781345746', 'SSC Freisen', 'Freisen (Saarland)', 49.550, 7.250),
 'Holz': ('781345732', 'proWIN Volleys TV Holz', 'Heusweiler-Holz', 49.330, 6.977),
 'Karlsruhe-Beiertheim': ('781345690', 'SV Karlsruhe-Beiertheim', 'Karlsruhe', 49.006, 8.404),
 'München': ('781345638', 'Pink Crew München', 'München', 48.137, 11.576),
 'Offenburg': ('781345658', 'Black Forest Volleys Offenburg', 'Offenburg', 48.472, 7.944),
 'Stuttgart': ('781345875', 'Sparda BSP Stuttgart', 'Stuttgart', 48.778, 9.180),
 'Unterhaching': ('781345608', 'TSV Unterhaching', 'Unterhaching', 48.067, 11.618),
 'Vilsbiburg II': ('781346195', 'Rote Raben Vilsbiburg II', 'Vilsbiburg', 48.449, 12.351),
 'Wiesbaden II': ('781345711', 'VC Wiesbaden II', 'Wiesbaden', 50.083, 8.241),
}
def staff(rows):
 result=[]
 for row in rows:
  if len(row)<2 or not (',' in row[0] and row[-1].casefold() in
      {'trainer','cheftrainer','co-trainer','head coach','coach','assistant coach'}):
   continue
  last,first=row[0].split(',',1)
  name=f'{first.strip()} {last.strip()}'
  if name not in result: result.append(name)
 return result

import json,re,datetime,urllib.request
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT='https://www.volleyball-bundesliga.de/cms/home/2_bundesliga_frauen/2_bundesliga_frauen_sued/tabellespielplan/'
SCHEDULE=ROOT+'spielplan.xhtml?playingScheduleMode=full'
TABLE=ROOT+'tabelle.xhtml'
class Rows(HTMLParser):
 def __init__(self):
  super().__init__(convert_charrefs=True); self.rows=[]; self.row=None; self.cell=None
 def handle_starttag(self,tag,attrs):
  if tag=='tr': self.row=[]
  if tag in ('td','th') and self.row is not None: self.cell=[]
 def handle_data(self,data):
  if self.cell is not None: self.cell.append(data)
 def handle_endtag(self,tag):
  if tag in ('td','th') and self.cell is not None:
   self.row.append(' '.join(' '.join(self.cell).split())); self.cell=None
  if tag=='tr' and self.row is not None:
   self.rows.append(self.row); self.row=None
def load(url):
 req=urllib.request.Request(url,headers={'User-Agent':'SGE-MatchCenter/0.18 (public league data; scheduled read only)','Accept-Language':'en-US,en;q=0.9'})
 with urllib.request.urlopen(req,timeout=30) as r: html=r.read().decode('utf-8','replace')
 p=Rows();p.feed(html);return p.rows
def date(s):
 s=s.replace('\u202f',' ').replace('\xa0',' ').replace('(*)','').strip()
 for fmt in ('%a, %m/%d/%y, %I:%M %p','%a, %m/%d/%Y, %I:%M %p','%d.%m.%Y %H:%M','%a, %d.%m.%y, %H:%M','%a, %d.%m.%Y, %H:%M'):
  try:return datetime.datetime.strptime(s,fmt).isoformat(timespec='minutes')
  except ValueError:pass
 return None
def parse_table(rows):
 result=[]
 for row in rows:
  if len(row)<6 or not row[0].isdigit():continue
  tail=row[-4:]
  if not (tail[0].isdigit() and tail[1].isdigit() and re.fullmatch(r'\d+:\d+',tail[2]) and tail[3].isdigit()):continue
  result.append(dict(rank=int(row[0]),name=row[1],played=int(tail[0]),wins=int(tail[1]),sets=tail[2],points=int(tail[3])))
 return result
def parse_games(rows):
 games={}
 for row in rows:
  if len(row)<5 or not row[1].isdigit():continue
  d=date(row[0])
  if not d:continue
  m=re.match(r'([0-3]):([0-3])(?:\s|/|$)',row[4]);score=[int(m[1]),int(m[2])] if m else None
  if score and not(max(score)==3 and min(score)<3):score=None
  games[row[1]]=dict(number=row[1],date=d,home=row[2],away=row[3],result=score,venue=row[4] if not score else '')
 return list(games.values())
if __name__=='__main__':
 standings=parse_table(load(TABLE));games=parse_games(load(SCHEDULE))
 if len(standings)!=13 or len(games)<100:raise RuntimeError(f'Unexpected source structure: {len(standings)} teams, {len(games)} matches; keep previous file')
 data=dict(fetched=datetime.datetime.now(ZoneInfo('Europe/Berlin')).isoformat(),sources=[TABLE,SCHEDULE],standings=standings,games=games)
 Path('league-data.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
 print(f'Validated {len(standings)} teams and {len(games)} matches')

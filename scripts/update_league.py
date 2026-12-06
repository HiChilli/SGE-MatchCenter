import json,re,datetime,urllib.request
from concurrent.futures import ThreadPoolExecutor
from team_profiles import TEAM_PAGE, TEAMS, staff
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT='https://www.volleyball-bundesliga.de/cms/home/2_bundesliga_frauen/2_bundesliga_frauen_sued/tabellespielplan/'
SCHEDULE=ROOT+'spielplan.xhtml?playingScheduleMode=full'
TABLE=ROOT+'tabelle.xhtml'
class Rows(HTMLParser):
 def __init__(self):
  super().__init__(convert_charrefs=True); self.rows=[]; self.row=None; self.cell=None; self.links=[]; self.rowlinks=[]
 def handle_starttag(self,tag,attrs):
  if tag=='tr': self.row=[]; self.rowlinks=[]
  if tag=='a' and self.row is not None: self.rowlinks.append(dict(attrs).get('href',''))
  if tag in ('td','th') and self.row is not None: self.cell=[]
 def handle_data(self,data):
  if self.cell is not None: self.cell.append(data)
 def handle_endtag(self,tag):
  if tag in ('td','th') and self.cell is not None:
   self.row.append(' '.join(' '.join(self.cell).split())); self.cell=None
  if tag=='tr' and self.row is not None:
   self.rows.append(self.row); self.links.append(self.rowlinks); self.row=None
def load(url,with_links=False):
 req=urllib.request.Request(url,headers={'User-Agent':'SGE-MatchCenter/0.20 (public league data; scheduled read only)','Accept-Language':'en-US,en;q=0.9'})
 with urllib.request.urlopen(req,timeout=30) as r: html=r.read().decode('utf-8','replace')
 p=Rows();p.feed(html);return list(zip(p.rows,p.links)) if with_links else p.rows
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
 for row,links in rows:
  if len(row)<5 or not row[1].isdigit():continue
  d=date(row[0])
  if not d:continue
  m=re.match(r'([0-3]):([0-3])(?:\s|/|$)',row[4]);score=[int(m[1]),int(m[2])] if m else None
  if score and not(max(score)==3 and min(score)<3):score=None
  games[row[1]]=dict(number=row[1],date=d,home=row[2],away=row[3],result=score,venue=row[4] if not score else '',ticker_ids=sorted(set(u.lower() for link in links if 'sams-score.de' in link or 'vbl-ticker.de' in link for u in re.findall(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}',link))))
 return list(games.values())
if __name__=='__main__':
 standings=parse_table(load(TABLE));games=parse_games(load(SCHEDULE,True))
 if (len(standings)!=len(TEAMS) or len(games)<100 or
     {g[k] for g in games for k in ('home','away')} != set(TEAMS)):raise RuntimeError(f'Unexpected source structure: {len(standings)} teams, {len(games)} matches; keep previous file')
 path=Path('league-data.json')
 previous=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
 # Preserve recorded venues when the VBL replaces the venue cell with a score.
 old={g['number']:g for g in previous.get('games',[])}
 for g in games:
  o=old.get(g['number'],{})
  if not g['venue'] and all(g[k]==o.get(k) for k in ('date','home','away')):
   g['venue']=o.get('venue','')
  if all(g[k]==o.get(k) for k in ('date','home','away')):
   g['ticker_ids']=sorted(set(g['ticker_ids']+o.get('ticker_ids',[])))
 stamp=datetime.datetime.now(ZoneInfo('Europe/Berlin')).isoformat()
 def profile(item):
  alias,(team_id,name,city,lat,lng)=item
  url=f'{TEAM_PAGE}?c.teamId={team_id}&c.view=teamMain'
  last=previous.get('teams',{}).get(alias,{})
  coaches=last.get('coaches',[]) if last.get('source')==url else []
  checked=last.get('checked') if coaches else None
  if not checked or datetime.datetime.fromisoformat(stamp)-datetime.datetime.fromisoformat(checked)>datetime.timedelta(days=1):
   try:
    names=staff(load(url))
    if names: coaches,checked=names,stamp
   except Exception as e:
    print(f'{alias}: keep last confirmed coaching staff ({type(e).__name__})')
  return alias,dict(name=name,city=city,point=[lat,lng],coaches=coaches,checked=checked,source=url)
 with ThreadPoolExecutor(max_workers=3) as pool:
  teams=dict(pool.map(profile,TEAMS.items()))
 data=dict(fetched=stamp,sources=[TABLE,SCHEDULE,TEAM_PAGE],standings=standings,games=games,teams=teams)
 Path('league-data.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
 print(f'Validated {len(standings)} teams and {len(games)} matches; {sum(bool(g.get("ticker_ids")) for g in games)} ticker IDs indexed')

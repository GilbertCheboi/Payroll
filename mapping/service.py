"""Private reverse lookup and public generic basemap. Never logs request targets."""
import io
import json
import math
import os
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs,urlsplit
from PIL import Image,ImageDraw,ImageFont

DB_PATH=os.environ.get('MAP_DATABASE','/data/kenya.sqlite3')
ATTRIBUTION='© OpenStreetMap contributors (ODbL)'
# Kenya extract bounding rectangle; extract edges can have no features.
COVERAGE=(33.8,-4.9,42.1,5.6)
MAX_FEATURES=14000
CACHE_BYTES=32*1024*1024
CACHE=OrderedDict(); CACHE_SIZE=0; LOCK=threading.Lock()
WORKERS=threading.BoundedSemaphore(2)
RATE_LOCK=threading.Lock(); RATE=[time.monotonic(),0]

def dbconnect():
    db=sqlite3.connect('file:'+DB_PATH+'?mode=ro',uri=True)
    started=time.monotonic()
    db.set_progress_handler(lambda: int(time.monotonic()-started>8),10000)
    db.execute('PRAGMA cache_size=-16384')
    return db

def ready():
    try:
        with closing(dbconnect()) as db:
            metadata=dict(db.execute('SELECT key,value FROM metadata'))
            return metadata if metadata.get('ready')=='true' else None
    except sqlite3.Error:
        return None

def features(db, box, kinds=None, limit=MAX_FEATURES, zoom=None, named_only=False, landmark_only=False):
    a,b,c,d=box
    sql='SELECT f.kind,f.name,f.tags,f.geometry FROM bounds b JOIN features f ON f.id=b.id WHERE b.maxlon>=? AND b.minlon<=? AND b.maxlat>=? AND b.minlat<=?'
    args=[a,c,b,d]
    if kinds:
        sql+=' AND f.kind IN ('+','.join('?' for _ in kinds)+')';args+=list(kinds)
    if named_only:
        sql += " AND f.name IS NOT NULL AND trim(f.name) != ''"
    if landmark_only:
        sql += " AND (f.kind != 'building' OR json_extract(f.tags,'$.amenity') IS NOT NULL OR json_extract(f.tags,'$.shop') IS NOT NULL OR json_extract(f.tags,'$.tourism') IS NOT NULL OR json_extract(f.tags,'$.leisure') IS NOT NULL)"
    if zoom is not None and zoom < 13:
        sql += " AND (f.kind='place' OR (f.kind='highway' AND json_extract(f.tags,'$.highway') IN ('motorway','trunk','primary','secondary')) OR f.kind IN ('natural','landuse'))"
    elif zoom is not None and zoom < 15:
        sql += " AND f.kind NOT IN ('building','poi')"
    return [(k,n,json.loads(t),json.loads(g)) for k,n,t,g in db.execute(sql+' LIMIT ?',args+[limit])]

def distance(lat,lon,point):
    x,y=point
    a=math.sin(math.radians(y-lat)/2)**2+math.cos(math.radians(lat))*math.cos(math.radians(y))*math.sin(math.radians(x-lon)/2)**2
    return 12742000*math.asin(min(1,math.sqrt(a)))

def nearest_point(lat,lon,points):
    # Project segment in a local tangent plane, then measure the resulting point.
    scale=max(.01,math.cos(math.radians(lat)))
    best=points[0]; score=distance(lat,lon,best)
    for p,q in zip(points,points[1:]):
        dx=(q[0]-p[0])*scale;dy=q[1]-p[1]
        t=max(0,min(1,(((lon-p[0])*scale)*dx+(lat-p[1])*dy)/(dx*dx+dy*dy))) if dx or dy else 0
        hit=(p[0]+t*(q[0]-p[0]),p[1]+t*(q[1]-p[1]))
        value=distance(lat,lon,hit)
        if value<score: best,score=hit,value
    return score,best

def reverse(lat,lon,layer):
    if not (COVERAGE[0]<=lon<=COVERAGE[2] and COVERAGE[1]<=lat<=COVERAGE[3]):
        return {'error':'Unable to geocode'}
    radius=.006 if layer=='poi' else .03
    kinds=('poi','building') if layer=='poi' else ('highway','place','poi')
    with closing(dbconnect()) as db:
        items=features(db,(lon-radius,lat-radius,lon+radius,lat+radius),kinds,3001,named_only=True,landmark_only=layer=='poi')
    # A capped partial set cannot prove its nearest result. Report unknown rather
    # than returning a farther label while an unexamined candidate may be nearer.
    if len(items)>3000: return {'error':'Unable to geocode'}
    candidates=[]
    for kind,name,tags,points in items:
        if not name: continue
        if layer=='poi' and kind=='building' and not any(k in tags for k in ('amenity','shop','tourism','leisure')): continue
        dist,point=nearest_point(lat,lon,points)
        maximum=500 if layer=='poi' else (3000 if kind=='place' else 500)
        if dist<=maximum: candidates.append((dist,kind,name,tags,point))
    if not candidates: return {'error':'Unable to geocode'}
    candidates.sort(key=lambda x:x[0])
    if layer=='poi':
        _,_,name,_,point=candidates[0]
        return {'lat':str(point[1]),'lon':str(point[0]),'name':name,'namedetails':{'name':name},'approximate':True,'licence':ATTRIBUTION}
    roads=[x for x in candidates if x[1]=='highway'];places=[x for x in candidates if x[1]=='place']
    chosen=(roads or places or candidates)[0]; address={}
    if roads: address['road']=roads[0][2]
    if places: address['town']=places[0][2]
    labels=list(dict.fromkeys(address.values())) or [chosen[2]]
    return {'display_name':', '.join(labels),'address':address,'lat':str(chosen[4][1]),'lon':str(chosen[4][0]),'approximate':True,'licence':ATTRIBUTION}

def lonlat(px,py,z):
    n=2**z
    return px/n*360-180,math.degrees(math.atan(math.sinh(math.pi*(1-2*py/n))))

def render(z,x,y):
    global CACHE_SIZE
    # Dataset identity keeps previously rendered tiles from surviving an atomic update.
    stat=os.stat(DB_PATH); key=(stat.st_ino,stat.st_mtime_ns,z,x,y)
    with LOCK:
        if key in CACHE:
            CACHE.move_to_end(key);return CACHE[key]
    left,top=lonlat(x,y,z);right,bottom=lonlat(x+1,y+1,z)
    with closing(dbconnect()) as db:
        items=features(db,(left,bottom,right,top),zoom=z)
    im=Image.new('RGB',(256,256),'#eeeade');draw=ImageDraw.Draw(im)
    def pixel(p):
        lon,lat=p; lat=max(-85.05112878,min(85.05112878,lat))
        return ((lon+180)/360*2**z*256-x*256,(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*2**z*256-y*256)
    labels=[]
    order={'landuse':0,'natural':1,'building':2,'waterway':3,'highway':4,'place':5,'poi':6}
    for kind,name,tags,points in sorted(items,key=lambda i:order[i[0]]):
        pts=[pixel(p) for p in points]
        if len(pts)>2 and kind in ('natural','landuse','building'):
            color='#a7cee0' if tags.get('natural') in ('water','bay') else '#cbdcb6' if kind!='building' else '#d5ccbc'
            if kind!='building' or z>=15: draw.polygon(pts,fill=color)
        elif len(pts)>1 and kind=='waterway': draw.line(pts,fill='#9ecbdd',width=2)
        elif len(pts)>1 and kind=='highway':
            road=tags.get('highway'); major=road in ('motorway','trunk','primary','secondary')
            if z<10 and not major: continue
            if z<13 and road in ('footway','path','service','track','steps'): continue
            width=(5 if major else 3) if z>=14 else (3 if major else 1)
            draw.line(pts,fill='#c4b69c',width=width+2)
            draw.line(pts,fill='#f4d597' if major else '#ffffff',width=width)
        if name and ((kind=='place' and z>=7) or (kind=='highway' and z>=15) or (kind=='poi' and z>=16)):
            anchor=pts[len(pts)//2]
            if 5<anchor[0]<240 and 5<anchor[1]<240: labels.append((anchor,name))
    used=set()
    for (px,py),name in labels:
        cell=(int(px)//80,int(py)//24)
        if cell in used: continue
        used.add(cell);draw.text((px,py),name[:34],fill='#454c43',stroke_width=2,stroke_fill='#fffdf5')
    output=io.BytesIO();im.save(output,format='PNG');payload=output.getvalue()
    with LOCK:
        previous=CACHE.pop(key,None)
        CACHE_SIZE-=len(previous) if previous else 0
        CACHE[key]=payload;CACHE_SIZE+=len(payload)
        while CACHE_SIZE>CACHE_BYTES:
            _,old=CACHE.popitem(last=False);CACHE_SIZE-=len(old)
    return payload

def allowed():
    with RATE_LOCK:
        now=time.monotonic()
        if now-RATE[0]>=1: RATE[:]=[now,0]
        RATE[1]+=1
        return RATE[1]<=50

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,status,data,content='application/json',public=False):
        if isinstance(data,dict): data=json.dumps(data).encode()
        self.send_response(status);self.send_header('Content-Type',content);self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','public, max-age=86400' if public else 'no-store')
        self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if len(self.path)>2048: return self.send(414,{'error':'Request too long'})
        path=urlsplit(self.path)
        if path.path=='/health':
            metadata=ready();return self.send(200 if metadata else 503,{'ready':bool(metadata),'dataset':metadata})
        if not allowed(): return self.send(429,{'error':'Rate limited'})
        if not WORKERS.acquire(timeout=5): return self.send(503,{'error':'Busy'})
        try:
            if not ready(): return self.send(503,{'error':'Dataset unavailable'})
            if path.path=='/reverse':
                query=parse_qs(path.query)
                try:
                    if any(len(v)!=1 for v in query.values()): raise ValueError
                    lat=float(query['lat'][0]);lon=float(query['lon'][0]);layer=query.get('layer',['address'])[0]
                    if not math.isfinite(lat) or not math.isfinite(lon) or not -90<=lat<=90 or not -180<=lon<=180 or layer not in ('address','poi') or query.get('format',['jsonv2'])[0]!='jsonv2': raise ValueError
                except (ValueError,KeyError): return self.send(400,{'error':'Invalid reverse parameters'})
                return self.send(200,reverse(lat,lon,layer))
            match=re.fullmatch(r'/tiles/(\d{1,2})/(\d{1,7})/(\d{1,7})\.png',path.path)
            if match:
                z,x,y=map(int,match.groups())
                if z>19 or x>=2**z or y>=2**z or path.query: return self.send(400,{'error':'Invalid tile'})
                return self.send(200,render(z,x,y),'image/png',True)
            return self.send(404,{'error':'Not found'})
        except (sqlite3.Error,OSError): self.send(503,{'error':'Dataset unavailable'})
        finally: WORKERS.release()

class Server(ThreadingHTTPServer):
    # Bound active connections as well as expensive processing.
    daemon_threads=True
    request_queue_size=16
    connections=threading.BoundedSemaphore(16)
    def process_request(self,request,address):
        if not self.connections.acquire(False): request.close();return
        try: super().process_request(request,address)
        except Exception: self.connections.release();raise
    def process_request_thread(self,request,address):
        request.settimeout(15)
        try: super().process_request_thread(request,address)
        finally: self.connections.release()

if __name__=='__main__': Server(('0.0.0.0',8080),Handler).serve_forever()

"""Build a bounded-memory, atomically published SQLite index from a local OSM extract."""
import argparse
import fcntl
import json
import os
import sqlite3
import time
from pathlib import Path
import osmium

SCHEMA = '''
CREATE TABLE features(id INTEGER PRIMARY KEY, kind TEXT, name TEXT, tags TEXT, geometry TEXT);
CREATE VIRTUAL TABLE bounds USING rtree(id,minlon,maxlon,minlat,maxlat);
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);
'''

class Importer(osmium.SimpleHandler):
    def __init__(self, db):
        super().__init__()
        self.db, self.count, self.started = db, 0, time.monotonic()
        self.nodes = 0
    def add(self, kind, tags, points):
        if not points:
            return
        self.count += 1
        keep = {k: tags[k] for k in ('name','highway','waterway','natural','landuse','building','amenity','shop','tourism','leisure','place','addr:street','addr:housenumber','addr:city') if k in tags}
        self.db.execute('INSERT INTO features VALUES(?,?,?,?,?)', (self.count,kind,keep.get('name',''),json.dumps(keep),json.dumps(points,separators=(',',':'))))
        xs, ys = zip(*points)
        self.db.execute('INSERT INTO bounds VALUES(?,?,?,?,?)',(self.count,min(xs),max(xs),min(ys),max(ys)))
        if self.count % 10000 == 0:
            self.db.commit()
            print(f'Indexed {self.count} features in {time.monotonic()-self.started:.0f}s', flush=True)
    def node(self, n):
        self.nodes += 1
        if self.nodes % 1000000 == 0:
            print(f"Scanned {self.nodes} nodes; retained {self.count} features", flush=True)
        t = n.tags
        if t.get('name') and any(k in t for k in ('amenity','shop','tourism','leisure','place','addr:street')):
            self.add('place' if 'place' in t else 'poi',t,[(n.location.lon,n.location.lat)])
    def way(self, w):
        t = w.tags
        kind = next((k for k in ('highway','waterway','natural','landuse','building') if k in t), None)
        if not kind and t.get('name') and any(k in t for k in ('amenity','shop','tourism','leisure')):
            kind = 'poi'
        # Keep identifiable buildings; anonymous national footprints are omitted.
        if kind == 'building' and not (t.get('name') or any(k in t for k in ('amenity','shop','tourism','leisure'))):
            return
        if kind:
            try:
                points = [(n.lon,n.lat) for n in w.nodes]
            except osmium.InvalidLocationError:
                return
            self.add(kind,t,points)

def _build(source, destination, source_date):
    dest = Path(destination)
    dest.parent.mkdir(parents=True,exist_ok=True)
    temporary = str(dest)+'.building'
    Path(temporary).unlink(missing_ok=True)
    db = sqlite3.connect(temporary)
    db.executescript('PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-32768;'+SCHEMA)
    handler = Importer(db)
    nodes = str(dest)+'.nodes'
    # A host interruption may leave an incomplete generated node index.
    Path(nodes).unlink(missing_ok=True)
    try:
        handler.apply_file(str(source),locations=True,idx='sparse_file_array,'+nodes)
        db.executemany('INSERT INTO metadata VALUES(?,?)', [('ready','true'),('source_date',source_date),('source','OpenStreetMap / Geofabrik Kenya'),('features',str(handler.count))])
        db.commit()
        db.execute('ANALYZE')
        db.close()
        with open(temporary, "rb") as published:
            os.fsync(published.fileno())
        os.chmod(temporary,0o444)
        os.replace(temporary,dest)
        print(f'Published {handler.count} features to {dest}',flush=True)
    finally:
        db.close()
        Path(nodes).unlink(missing_ok=True)

def build(source, destination, source_date):
    Path(destination).parent.mkdir(parents=True,exist_ok=True)
    with open(str(destination)+'.lock','a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('An import is already running for this database') from None
        return _build(source,destination,source_date)

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source'); parser.add_argument('destination'); parser.add_argument('--source-date',required=True)
    args=parser.parse_args()
    build(args.source,args.destination,args.source_date)

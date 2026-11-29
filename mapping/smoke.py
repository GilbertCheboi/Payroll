"""Offline smoke check with public Eldoret town-centre coordinates, never attendance data."""
import argparse
import io
import json
import math
from pathlib import Path
from PIL import Image
import service

parser=argparse.ArgumentParser()
parser.add_argument('--database',default='mapping/data/kenya.sqlite3')
parser.add_argument('--output',default='mapping/data/eldoret-smoke.png')
args=parser.parse_args()
service.DB_PATH=args.database
metadata=service.ready()
assert metadata and int(metadata['features'])>10000, 'Kenya dataset not ready'
lat,lon,z=.5143,35.2698,16
x=int((lon+180)/360*2**z)
y=int((1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*2**z)
preview=Image.new('RGB',(768,768))
for row in range(3):
    for col in range(3):
        data=service.render(z,x+col-1,y+row-1)
        tile=Image.open(io.BytesIO(data))
        assert tile.size==(256,256)
        preview.paste(tile,(col*256,row*256))
assert len(preview.getcolors(768*768))>8,'Expected real rendered streets'
address=service.reverse(lat,lon,'address')
assert address.get('address'),'Expected a mapped street or locality in Eldoret'
poi=service.reverse(lat,lon,'poi')
assert poi.get('name'),'Expected a real named Eldoret POI within 500 metres'
assert service.reverse(50,0,'address')=={'error':'Unable to geocode'}
Path(args.output).parent.mkdir(parents=True,exist_ok=True)
preview.save(args.output)
print(json.dumps({'dataset':metadata,'public_eldoret_label':address.get('display_name'),'public_eldoret_poi':poi.get('name'),'png':args.output,'png_size':[768,768]}))

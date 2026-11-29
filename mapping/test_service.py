import importlib.util
import io
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen
from PIL import Image
import import_osm
import service

FIXTURE='''<osm version="0.6"><node id="1" lat="0.514" lon="35.269"/><node id="2" lat="0.514" lon="35.271"/>
<node id="3" lat="0.515" lon="35.270"><tag k="name" v="Fixture Clinic"/><tag k="amenity" v="clinic"/></node>
<node id="4" lat="0.520" lon="35.270"><tag k="name" v="Distant Clinic"/><tag k="amenity" v="clinic"/></node>
<node id="5" lat="0.514" lon="35.270"><tag k="name" v="Fixture Town"/><tag k="place" v="town"/></node>
<node id="6" lat="0.530" lon="35.270"/><node id="7" lat="0.530" lon="35.271"/><node id="8" lat="0.531" lon="35.271"/><node id="9" lat="0.531" lon="35.270"/>
<way id="2"><nd ref="6"/><nd ref="7"/><nd ref="8"/><nd ref="9"/><nd ref="6"/><tag k="name" v="Fixture Pharmacy"/><tag k="building" v="yes"/><tag k="amenity" v="pharmacy"/></way>
<way id="1"><nd ref="1"/><nd ref="2"/><tag k="name" v="Fixture Road"/><tag k="highway" v="primary"/></way></osm>'''

class MapsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();p=Path(cls.temp.name)
        (p/'mini.osm').write_text(FIXTURE)
        import_osm.build(p/'mini.osm',p/'map.db','fixture')
        service.DB_PATH=str(p/'map.db')
        cls.server=service.Server(('127.0.0.1',0),service.Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url='http://127.0.0.1:'+str(cls.server.server_port)
    @classmethod
    def tearDownClass(cls): cls.server.shutdown();cls.server.server_close();cls.temp.cleanup()
    def get(self,path):
        service.RATE[:]=[time.monotonic(),0]
        return urlopen(self.url+path)
    def test_address_real_line_projection(self):
        result=service.reverse(.514,35.270,'address')
        self.assertEqual(result['address']['road'],'Fixture Road')
        self.assertAlmostEqual(float(result['lon']),35.270,places=5)
    def test_poi_within_500m_and_unknown(self):
        self.assertEqual(service.reverse(.514,35.270,'poi')['name'],'Fixture Clinic')
        self.assertEqual(service.reverse(.50,35.270,'poi'),{'error':'Unable to geocode'})
        self.assertEqual(service.reverse(.525,35.270,'poi'),{'error':'Unable to geocode'})
        self.assertEqual(service.reverse(40,1,'address'),{'error':'Unable to geocode'})
    def test_named_building_amenity_is_landmark(self):
        self.assertEqual(service.reverse(.5305,35.2705,'poi')['name'],'Fixture Pharmacy')
    def test_dense_unnamed_buildings_do_not_hide_landmarks(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            destination=Path(directory)/'dense.db'
            with sqlite3.connect(service.DB_PATH) as source, sqlite3.connect(destination) as db:
                source.backup(db)
                rows=[(10000+i,'building','','{}','[[35.270,0.514]]') for i in range(3100)]
                db.executemany('INSERT INTO features VALUES(?,?,?,?,?)',rows)
                db.executemany('INSERT INTO bounds VALUES(?,?,?,?,?)',[(r[0],35.270,35.270,.514,.514) for r in rows])
                db.execute('INSERT INTO features VALUES(?,?,?,?,?)',(20000,'building','Nearest Clinic','{"amenity":"clinic"}','[[35.270,0.514]]'))
                db.execute('INSERT INTO bounds VALUES(?,?,?,?,?)',(20000,35.270,35.270,.514,.514))
            old=service.DB_PATH
            try:
                service.DB_PATH=str(destination)
                self.assertEqual(service.reverse(.514,35.270,'poi')['name'],'Nearest Clinic')
            finally: service.DB_PATH=old

    def test_http_validation(self):
        for path in ('/reverse?lat=nan&lon=35','/reverse?lat=0&lon=181','/reverse?lat=0&lon=35&layer=evil','/reverse?lat=0&lat=1&lon=35','/tiles/20/0/0.png','/tiles/1/2/0.png'):
            with self.assertRaises(HTTPError) as err: self.get(path)
            self.assertEqual(err.exception.code,400)
    def test_health_and_no_private_cache(self):
        response=self.get('/reverse?lat=0.514&lon=35.270&layer=poi')
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        self.assertEqual(json.load(response)['name'],'Fixture Clinic')
        self.assertTrue(json.load(self.get('/health'))['ready'])
    def test_real_png_and_bounded_cache(self):
        z=16;x=int((35.270+180)/360*2**z);y=int((1-math.asinh(math.tan(math.radians(.514)))/math.pi)/2*2**z)
        response=self.get(f'/tiles/{z}/{x}/{y}.png');payload=response.read()
        im=Image.open(io.BytesIO(payload));self.assertEqual(im.size,(256,256));self.assertGreater(len(im.getcolors(65536)),2)
        self.assertEqual(service.render(z,x,y),payload)
        old=service.CACHE_BYTES
        try:
            service.CACHE_BYTES=1000
            service.render(z,x+1,y)
            self.assertLessEqual(service.CACHE_SIZE,1000)
        finally: service.CACHE_BYTES=old
    def test_throttle(self):
        service.RATE[:]=[time.monotonic(),50]
        with self.assertRaises(HTTPError) as err: urlopen(self.url+'/reverse?lat=0&lon=35')
        self.assertEqual(err.exception.code,429)
    def test_busy_is_503(self):
        service.WORKERS.acquire(); service.WORKERS.acquire()
        try:
            with self.assertRaises(HTTPError) as err: self.get('/tiles/0/0/0.png')
            self.assertEqual(err.exception.code,503)
        finally: service.WORKERS.release();service.WORKERS.release()
    def test_failed_import_preserves_published_database(self):
        destination=Path(service.DB_PATH)
        original=destination.read_bytes()
        with self.assertRaises(Exception): import_osm.build('/tmp/missing-payroll-test-extract.osm',destination,'bad')
        self.assertEqual(destination.read_bytes(),original)
        self.assertTrue(service.ready())
    def test_unready_is_503(self):
        old=service.DB_PATH
        try:
            service.DB_PATH='/tmp/nonexistent-payroll-map-db'
            with self.assertRaises(HTTPError) as err: self.get('/health')
            self.assertEqual(err.exception.code,503)
        finally: service.DB_PATH=old

if __name__=='__main__': unittest.main()

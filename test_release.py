import concurrent.futures
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError

class LiveRelease(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));self.port=sock.getsockname()[1]
        self.env=dict(os.environ,DESK_DATA=self.tmp.name,PORT=str(self.port),DESK_INITIAL_PASSWORD="a-long-password",DESK_FEED_KEY="collector-secret",OPENAI_API_KEY="")
        self.start()
    def start(self):
        self.proc=subprocess.Popen([sys.executable,"app.py"],env=self.env,stderr=subprocess.DEVNULL,stdout=subprocess.DEVNULL)
        for _ in range(100):
            try:self.req("site");return
            except OSError:time.sleep(.03)
        self.fail("Startup failed")
    def tearDown(self):
        self.proc.terminate();self.proc.wait();self.tmp.cleanup()
    def req(self,p,data=None,h=None):
        req=Request(f"http://127.0.0.1:{self.port}/api/"+p,data=None if data is None else json.dumps(data).encode(),headers={"Content-Type":"application/json",**(h or {})})
        with urlopen(req) as res:return json.load(res),res.headers
    def login(self,name="admin",pw="a-long-password"):
        return {"Cookie":self.req("login",{"name":name,"password":pw})[1]["Set-Cookie"].split(";")[0]}
    def test_end_to_end(self):
        self.assertEqual(self.req("site")[0]["rooms"],[])
        with self.assertRaises(HTTPError):self.req("board")
        admin=self.login()
        self.req("user",{"name":"engineer","password":"unique-password","role":"technician"},admin)
        staff=self.login("engineer","unique-password")
        with self.assertRaises(HTTPError):self.req("inventory",{"room":"1","ap":"A","switch":"S"},staff)
        for room,ap in (("204","East"),("208","West")):self.req("inventory",{"room":room,"ap":ap,"switch":"SW"},admin)
        now=time.time()
        feed={"Authorization":"Bearer collector-secret"}
        def observe(status,at):self.req("telemetry",{"device":"SW","status":status,"observed_at":at},feed)
        observe("offline",now-2);observe("online",now-3)
        tokens=["a"*40,"b"*40]
        def send(i):self.req("report",{"room":["204","208"][i],"message":"Wi-Fi unavailable","lang":"en","receipt":tokens[i]})
        with concurrent.futures.ThreadPoolExecutor() as pool:list(pool.map(send,[0,1,0]))
        board=self.req("board",h=staff)[0];self.assertEqual(len(board["tickets"]),1)
        t=board["tickets"][0];self.assertEqual(len(t["reports"]),2)
        i=t["id"];self.req("ticket",{"action":"claim","id":i},staff)
        self.req("ticket",{"action":"note","id":i,"note":"Investigating upstream power."},staff)
        observe("online",now)
        self.req("respond",{"action":"working"},{"X-Receipt":tokens[0]})
        self.req("respond",{"action":"offline"},{"X-Receipt":tokens[1]})
        self.req("ticket",{"action":"close","id":i},staff)
        self.proc.terminate();self.proc.wait();self.start()
        self.assertEqual(self.req("status",h={"X-Receipt":tokens[0]})[0]["ticket_stage"],"closed")
        self.assertNotEqual(self.req("status",h={"X-Receipt":tokens[1]})[0]["incident"],i)
        self.req("logout",{},staff)
        with self.assertRaises(HTTPError):self.req("board",h=staff)
    def test_assets(self):
        for p in ("/","/technician","/desk.js","/desk.css","/qr.js"):
            with urlopen(f"http://127.0.0.1:{self.port}"+p) as res:self.assertGreater(len(res.read()),200)

import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
import time

DATA = Path(os.getenv("DESK_DATA", Path(__file__).resolve().parent / "data"))
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
TTL = int(os.getenv("DESK_FRESH_SECONDS","300"))

def connect():
    db = sqlite3.connect(DATA/"desk.sqlite3", timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("pragma foreign_keys=on")
    return db

def hashed(value):
    return hashlib.sha256(value.encode()).hexdigest()

def password(value,salt):
    return hashlib.scrypt(value.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()

def add_user(db,name,pw,role):
    if role not in ("admin","technician") or len(pw)<12 or len(pw)>256:
        raise ValueError("Choose a password of 12–256 characters and a valid role.")
    salt=secrets.token_hex(16)
    db.execute("insert into users values(?,?,?,?)",(name,salt,password(pw,salt),role))

def init():
    with connect() as db:
        db.execute("pragma journal_mode=WAL")
        db.executescript("""
        create table if not exists users(name text primary key,salt text,hash text,role text);
        create table if not exists sessions(hash text primary key,user text references users,expires real);
        create table if not exists limits(bucket text primary key,count integer,until real);
        create table if not exists settings(k text primary key,v text);
        create table if not exists devices(name text primary key,kind text,parent text references devices,status text default 'unknown',seen real default 0,episode real default 0);
        create table if not exists rooms(name text primary key,ap text references devices);
        create table if not exists incidents(id integer primary key,title text,device text,episode real,stage text default 'open',owner text references users,parent integer references incidents,created real);
        create unique index if not exists outage on incidents(device,episode) where device is not null;
        create table if not exists reports(id integer primary key,receipt text unique,room text,msg text,lang text,symptom text,summary text,stage text default 'open',incident integer references incidents);
        create table if not exists events(id integer primary key,incident integer references incidents,at real,actor text,detail text);
        create table if not exists outages(device text,at real);
        """)
        db.execute("begin immediate")
        if not db.execute("select 1 from users").fetchone():
            pw=os.environ.get("DESK_INITIAL_PASSWORD") or secrets.token_urlsafe(20)
            add_user(db,"admin",pw,"admin")
            if not os.environ.get("DESK_INITIAL_PASSWORD"):
                with os.fdopen(os.open(DATA/"initial-password.txt",os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),"w") as f:f.write(pw)
        if not db.execute("select 1 from settings where k='feed'").fetchone():
            key=os.environ.get("DESK_FEED_KEY") or secrets.token_urlsafe(32)
            db.execute("insert into settings values('feed',?)",(hashed(key),))
            if not os.environ.get("DESK_FEED_KEY"):
                with os.fdopen(os.open(DATA/"telemetry-key.txt",os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),"w") as f:f.write(key)

def rows(db,sql,args=()):
    return [dict(x) for x in db.execute(sql,args)]

def event(db,i,actor,detail):
    db.execute("insert into events(incident,at,actor,detail) values(?,?,?,?)",(i,time.time(),actor,detail))

def open_ticket(db,title,device=None,episode=None,parent=None):
    return db.execute("insert into incidents(title,device,episode,parent,created) values(?,?,?,?,?)",(title,device,episode,parent,time.time())).lastrowid

def health(row):
    return row["status"] if time.time()-row["seen"]<=TTL else "unknown"

def path(db,room):
    devices=rows(db,"select d.* from rooms r join devices ap on r.ap=ap.name join devices d on d.name in (ap.name,ap.parent) where r.name=? order by case d.kind when 'switch' then 0 else 1 end",(room,))
    if not devices:raise ValueError("Select a registered room.")
    for d in devices:d["health"]=health(d)
    return devices

def current_fault(db,room):
    return next((d for d in path(db,room) if d["health"]=="offline"),None)

def related(db,fault):
    return rows(db,"select id,title from incidents where device=? and episode=?",(fault["name"],fault["episode"])) if fault else []

def ingest(db,device,status,at):
    if status not in ("online","offline") or not time.time()-TTL<=at<=time.time()+5:
        raise ValueError("Supply a recent observation with online or offline status.")
    old=db.execute("select * from devices where name=?",(device,)).fetchone()
    if not old:raise ValueError("Unknown device ID.")
    if at<=old["seen"]:return
    changed=status!=old["status"]
    db.execute("update devices set status=?,seen=?,episode=? where name=?",(status,at,at if changed else old["episode"],device))
    if changed and status=="offline":db.execute("insert into outages values(?,?)",(device,at))
    if changed and status=="online":
        for t in rows(db,"select id from incidents where device=? and stage='open'",(device,)):
            verify(db,t["id"],"Telemetry")

def verify(db,i,actor):
    db.execute("update incidents set stage='verifying' where id=?",(i,))
    db.execute("update reports set stage='verify' where incident=? and stage='open'",(i,))
    event(db,i,actor,"Recovery check requested from reporting residents.")

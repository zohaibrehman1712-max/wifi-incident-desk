"""Live Wi-Fi incident desk. WSGI entry point: app:application."""
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import make_server, WSGIServer
from agent import investigate
import store as s

s.init()
WEB=Path(__file__).resolve().parent
class Error(Exception):
    def __init__(self,status,msg):self.status=status;super().__init__(msg)
def need(condition,code,msg):
    if not condition:raise Error(code,msg)
def field(b,k,limit):
    value=b.get(k)
    need(isinstance(value,str) and 0<len(value.strip())<=limit,"400 Bad Request","Check "+k+".")
    return value.strip()
def limit(db,key,count,seconds):
    now=time.time()
    db.execute("delete from limits where until<=?",(now,))
    db.execute("insert into limits values(?,1,?) on conflict(bucket) do update set count=count+1",(key,now+seconds))
    n=db.execute("select count from limits where bucket=?",(key,)).fetchone()[0]
    db.commit()
    need(n<=count,"429 Too Many Requests","Too many requests. Try again later.")
def agent_result(db,room,msg):
    def lookup(name):
        if name=="read_room_path":return [x["name"] for x in s.path(db,room)]
        if name=="read_device_health":return [{"device":x["name"],"health":x["health"],"seen":x["seen"]} for x in s.path(db,room)]
        if name=="find_related_incident":return s.related(db,s.current_fault(db,room))
        raise ValueError("Unknown tool")
    if os.environ.get("OPENAI_API_KEY"):
        try:return investigate(msg,lookup)
        except (OSError,ValueError,KeyError,TypeError,IndexError):pass
    return "unknown","","Local triage",[],""
def route(env,db,b,headers):
    p=env["PATH_INFO"].removeprefix("/api/");method=env["REQUEST_METHOD"]
    ck=SimpleCookie();ck.load(env.get("HTTP_COOKIE",""))
    sid=ck["desk"].value if "desk" in ck else ""
    user=db.execute("select u.name,u.role from sessions t join users u on u.name=t.user where t.hash=? and t.expires>?",(s.hashed(sid),time.time())).fetchone()
    who=user["name"] if user else ""
    def session_cookie(value,age):
        headers.append(("Set-Cookie","desk="+value+"; HttpOnly; SameSite=Strict; Path=/; Max-Age="+str(age)+("; Secure" if os.getenv("DESK_HTTPS")=="1" else "")))
    def resident():
        token=env.get("HTTP_X_RECEIPT","")
        need(re.fullmatch(r"[A-Za-z0-9_-]{32,128}",token),"403 Forbidden","Invalid report link.")
        r=db.execute("select * from reports where receipt=?",(s.hashed(token),)).fetchone()
        need(r,"404 Not Found","Report unavailable.")
        return r
    if p=="site" and method=="GET":
        return {"ai_available":bool(os.getenv("OPENAI_API_KEY")),"rooms":[r[0] for r in db.execute("select name from rooms order by name")],"user":dict(user) if user else None}
    if p=="status" and method=="GET":
        r=resident();t=db.execute("select stage,device from incidents where id=?",(r["incident"],)).fetchone()
        return {k:r[k] for k in ("room","msg","lang","stage","incident","symptom")}|{"ticket_stage":t["stage"],"ask":not t["device"] and r["symptom"]=="unknown" and r["stage"]=="open"}
    if p not in ("login","telemetry","report","respond"):
        need(user,"401 Unauthorized","Sign in to the technician desk.")
    if p in ("inventory","user"):need(user["role"]=="admin","403 Forbidden","Administrator access required.")
    if p=="board" and method=="GET":
        tickets=s.rows(db,"select * from incidents order by id desc")
        for t in tickets:
            t["reports"]=s.rows(db,"select id,room,msg,summary,stage from reports where incident=?",(t["id"],))
            t["events"]=s.rows(db,"select at,actor,detail from events where incident=? order by id",(t["id"],))
        devices=s.rows(db,"select * from devices order by name")
        for d in devices:d["health"]=s.health(d)
        return {"tickets":tickets,"devices":devices,"rooms":s.rows(db,"select * from rooms order by name"),"recurring":s.rows(db,"select device,count(*) total from outages where at>? group by device having count(*)>=3",(time.time()-604800,))}
    need(method=="POST","405 Method Not Allowed","POST required.")
    need(env.get("CONTENT_TYPE","").split(";")[0]=="application/json","415 Unsupported Media Type","JSON required.")
    if p=="login":
        limit(db,"login:"+env.get("REMOTE_ADDR",""),30,300)
        name=field(b,"name",80);pw=field(b,"password",256)
        u=db.execute("select * from users where name=?",(name,)).fetchone()
        guess=s.password(pw,u["salt"] if u else "00"*16)
        need(u and hmac.compare_digest(guess,u["hash"]),"401 Unauthorized","Invalid credentials.")
        sid=secrets.token_urlsafe(32);db.execute("delete from sessions where expires<=?",(time.time(),))
        db.execute("insert into sessions values(?,?,?)",(s.hashed(sid),name,time.time()+28800))
        session_cookie(sid,28800);return {"ok":True}
    if p=="report":
        token=field(b,"receipt",128);need(re.fullmatch(r"[A-Za-z0-9_-]{32,128}",token),"400 Bad Request","Invalid receipt.")
        room=field(b,"room",80);msg=field(b,"message",1600);lang=field(b,"lang",2)
        need(lang in ("en","ar","ur"),"400 Bad Request","Unsupported language.")
        s.path(db,room)
        if db.execute("select 1 from reports where receipt=?",(s.hashed(token),)).fetchone():return {"ok":True}
        limit(db,"report:"+env.get("REMOTE_ADDR",""),60,600)
        consent=b.get("ai_consent") is True
        symptom,summary,mode,tools,note=agent_result(db,room,msg) if consent else ("unknown","","Local triage",[],"")
    db.execute("begin immediate")
    if p=="report":
        if db.execute("select 1 from reports where receipt=?",(s.hashed(token),)).fetchone():return {"ok":True}
        fault=s.current_fault(db,room);matches=s.related(db,fault)
        i=matches[0]["id"] if matches else s.open_ticket(db,fault["name"]+" unreachable",fault["name"],fault["episode"]) if fault else s.open_ticket(db,"Room "+room+" connectivity")
        db.execute("insert into reports(receipt,room,msg,lang,symptom,summary,incident) values(?,?,?,?,?,?,?)",(s.hashed(token),room,msg,lang,symptom,summary,i))
        evidence=" → ".join(d["name"]+" ("+d["health"]+")" for d in s.path(db,room))
        s.event(db,i,mode,"Room "+room+" · "+evidence+(" · Resident allowed AI assistance" if consent else " · Local processing selected"))
        if tools:s.event(db,i,mode,", ".join(tools)+" · "+note)
    elif p=="telemetry":
        expected=db.execute("select v from settings where k='feed'").fetchone()[0]
        need(hmac.compare_digest(s.hashed(env.get("HTTP_AUTHORIZATION","").removeprefix("Bearer ")),expected) and env.get("HTTP_AUTHORIZATION","").startswith("Bearer "),"403 Forbidden","Invalid telemetry credential.")
        s.ingest(db,field(b,"device",80),field(b,"status",10),float(b["observed_at"]))
    elif p=="respond":
        r=resident();i=r["incident"];a=b["action"]
        if a in ("slow","invisible","no_internet") and r["stage"]=="open" and r["symptom"]=="unknown":
            db.execute("update reports set symptom=? where id=?",(a,r["id"]))
            check={"slow":"Check channel use and client load.","invisible":"Verify coverage and SSID broadcast.","no_internet":"Check DHCP, DNS and gateway connectivity."}[a]
            s.event(db,i,"Resident","Room "+r["room"]+": "+a+". "+check)
        elif r["stage"]=="verify" and a in ("working","offline"):
            if a=="working":db.execute("update reports set stage='confirmed' where id=?",(r["id"],))
            else:
                child=s.open_ticket(db,"Room "+r["room"]+" recovery follow-up",parent=i)
                db.execute("update reports set incident=?,stage='open' where id=?",(child,r["id"]))
                s.event(db,child,"Resident","Still offline after incident #"+str(i))
                s.event(db,i,"Resident","Continued investigation in #"+str(child))
            s.event(db,i,"Resident","Room "+r["room"]+": "+a)
        else:raise ValueError("This response no longer applies.")
    elif p=="logout":
        db.execute("delete from sessions where hash=?",(s.hashed(sid),));session_cookie("",0)
    elif p=="user":
        s.add_user(db,field(b,"name",80),field(b,"password",256),field(b,"role",20))
    elif p=="inventory":
        sw,ap,room=[field(b,k,80) for k in ("switch","ap","room")]
        for name,kind,parent in [(sw,"switch",None),(ap,"ap",sw)]:
            old=db.execute("select kind,parent from devices where name=?",(name,)).fetchone()
            if old and tuple(old)!=(kind,parent):raise ValueError("Device ID already belongs to another path.")
            db.execute("insert or ignore into devices(name,kind,parent) values(?,?,?)",(name,kind,parent))
        db.execute("insert into rooms values(?,?) on conflict(name) do update set ap=excluded.ap",(room,ap))
    elif p=="ticket":
        i=int(b["id"]);t=db.execute("select * from incidents where id=?",(i,)).fetchone()
        need(t and t["stage"]!="closed","409 Conflict","Incident already closed or unavailable.")
        a=b["action"]
        if a=="claim":db.execute("update incidents set owner=? where id=?",(who,i));s.event(db,i,who,"Assigned to "+who)
        elif a=="note":s.event(db,i,who,field(b,"note",1500))
        elif a=="split":
            r=db.execute("select id,room from reports where id=? and incident=? and stage='open'",(b["report"],i)).fetchone()
            if not r or not t["device"]:raise ValueError("Select an open grouped report.")
            child=s.open_ticket(db,"Room "+r["room"]+" investigation",parent=i)
            db.execute("update reports set incident=? where id=?",(child,r["id"]))
            s.event(db,i,who,"Separated room "+r["room"]+" into #"+str(child));s.event(db,child,who,"Separated from #"+str(i))
        elif a=="verify" and not t["device"] and t["stage"]=="open":s.verify(db,i,who)
        elif a=="close" and t["stage"]=="verifying" and not db.execute("select 1 from reports where incident=? and stage!='confirmed'",(i,)).fetchone():
            db.execute("update incidents set stage='closed' where id=?",(i,));s.event(db,i,who,"Closed after recovery checks.")
        else:raise ValueError("Action unavailable in the current incident state.")
    else:raise Error("404 Not Found","Unknown route.")
    return {"ok":True}

def application(env,start):
    p=env["PATH_INFO"];headers=[("Cache-Control","no-store"),("Referrer-Policy","no-referrer"),("X-Content-Type-Options","nosniff"),("X-Frame-Options","DENY")]
    status="200 OK";mime="application/json"
    try:
        static={"/":"index.html","/technician":"index.html","/desk.css":"desk.css","/desk.js":"desk.js","/qr.js":"qr.js"}
        if p in static and env["REQUEST_METHOD"]=="GET":
            name=static[p];data=(WEB/name).read_bytes();mime={"html":"text/html; charset=utf-8","css":"text/css","js":"text/javascript"}[name.split(".")[-1]]
        else:
            need(p.startswith("/api/"),"404 Not Found","Unknown page.")
            size=int(env.get("CONTENT_LENGTH") or 0);need(0<=size<=16000,"413 Payload Too Large","Request too large.")
            b=json.loads(env["wsgi.input"].read(size)) if size else {};need(isinstance(b,dict),"400 Bad Request","Expected a JSON object.")
            with closing(s.connect()) as db,db:result=route(env,db,b,headers)
            data=json.dumps(result).encode()
    except (Error,ValueError,TypeError,KeyError,sqlite3.IntegrityError) as e:
        status=e.status if isinstance(e,Error) else "400 Bad Request"
        data=json.dumps({"error":"That record already exists or is invalid." if isinstance(e,sqlite3.IntegrityError) else str(e)}).encode()
    start(status,headers+[("Content-Type",mime),("Content-Length",str(len(data)))])
    return [data]

class Server(ThreadingMixIn,WSGIServer):
    daemon_threads=True
if __name__=="__main__":
    host=os.getenv("DESK_HOST","127.0.0.1");port=int(os.getenv("PORT","8080"))
    print(f"Resident portal: http://{host}:{port}/\nTechnician desk: http://{host}:{port}/technician\nInitial administrator: admin. Credentials directory: {s.DATA}",flush=True)
    with make_server(host,port,application,server_class=Server) as server:server.serve_forever()

"""Forward timestamped samples from existing Prometheus device-health metrics."""
import argparse
import json
import os
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

def transfer(cfg):
    query_url=cfg["prometheus"].rstrip("/")+"/api/v1/query?"
    feed_url=cfg["desk"].rstrip("/")+"/api/telemetry"
    feed_key=os.environ["DESK_FEED_KEY"]
    for device,query in cfg["queries"].items():
        try:
            headers={}
            if os.getenv("PROMETHEUS_TOKEN"): headers["Authorization"]="Bearer "+os.environ["PROMETHEUS_TOKEN"]
            def vector(expression):
                with urlopen(Request(query_url+urlencode({"query":expression}),headers=headers),timeout=8) as res:
                    result=json.load(res)["data"]["result"]
                if len(result)!=1: raise ValueError("Expected one series")
                return result[0]
            item=vector(query)
            # Instant-vector evaluation timestamps can be newer than the source sample.
            # Evaluate timestamp() at the same instant as the first query.
            instant=item["value"][0]
            with urlopen(Request(query_url+urlencode({"query":"timestamp("+query+")","time":instant}),headers=headers),timeout=8) as res:
                stamps=json.load(res)["data"]["result"]
            if len(stamps)!=1: raise ValueError("Missing source timestamp")
            value=float(item["value"][1])
            if value not in (0,1): raise ValueError("Expected a 0/1 health metric")
            observation={"device":device,"status":"online" if value else "offline","observed_at":float(stamps[0]["value"][1])}
            req=Request(feed_url,data=json.dumps(observation).encode(),headers={"Authorization":"Bearer "+feed_key,"Content-Type":"application/json"})
            with urlopen(req,timeout=8) as res: res.read()
            print(device,observation["status"],flush=True)
        except (OSError,ValueError,KeyError,IndexError) as error:
            print(device,"observation skipped:",error,flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("config");parser.add_argument("--once",action="store_true")
    args=parser.parse_args();cfg=json.loads(Path(args.config).read_text())
    while True:
        transfer(cfg)
        if args.once: break
        time.sleep(30)

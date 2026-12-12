"""Local operator commands for a deployed Incident Desk database."""
import argparse
from contextlib import closing
from getpass import getpass
from pathlib import Path
import secrets
import sqlite3
import store

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="command",required=True)
    reset=sub.add_parser("password");reset.add_argument("username")
    backup=sub.add_parser("backup");backup.add_argument("destination",type=Path)
    sub.add_parser("rotate-feed")
    args=parser.parse_args()
    store.init()
    with closing(store.connect()) as db,db:
        if args.command=="password":
            pw=getpass("New password: ")
            if not 12<=len(pw)<=256 or pw!=getpass("Confirm password: "):parser.error("Enter matching passwords of 12–256 characters.")
            salt=secrets.token_hex(16)
            updated=db.execute("update users set salt=?,hash=? where name=?",(salt,store.password(pw,salt),args.username))
            if not updated.rowcount:parser.error("Unknown user.")
            db.execute("delete from sessions where user=?",(args.username,))
            print("Password changed and existing sessions revoked.")
        elif args.command=="backup":
            with args.destination.open("xb"):pass
            args.destination.chmod(0o600)
            with closing(sqlite3.connect(args.destination)) as target:db.backup(target)
            print("Backup created:",args.destination)
        else:
            key=secrets.token_urlsafe(32)
            db.execute("update settings set v=? where k='feed'",(store.hashed(key),))
            db.commit()
            # Persist the current local credential for the operator.
            import os
            with os.fdopen(os.open(store.DATA/"telemetry-key.txt",os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),"w") as f:f.write(key)
            print("New feed key written to",store.DATA/"telemetry-key.txt")
if __name__=="__main__":main()

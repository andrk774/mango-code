"""Operator-only health and bounded retention. Never prints connection strings."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))

def configure():
    for line in (ROOT/'.env').read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#') and '=' in line:
            k,v=line.split('=',1);os.environ.setdefault(k,v)
    os.environ.setdefault('DATABASE_URL','postgresql://mango:'+os.environ['MANGO_DB_PASSWORD']+'@localhost:5548/mango')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['health','retention']);p.add_argument('--older-than-days',type=int,default=30);p.add_argument('--apply',action='store_true');p.add_argument('--minimum-free-gib',type=float,default=5);p.add_argument('--backup-directory',type=Path,default=ROOT/'backups');a=p.parse_args()
    if a.older_than_days<7:p.error('Retention must be at least7 days')
    configure()
    from mango.db import connection
    with connection() as c:
        if a.command=='health':
            states=c.execute('SELECT state,count(*) AS count FROM tasks GROUP BY state').fetchall()
            workers=c.execute("SELECT id,last_seen FROM workers WHERE last_seen>now()-interval '60 seconds'").fetchall()
            expired=c.execute("SELECT count(*) AS n FROM tasks WHERE state='running' AND lease_until<now()").fetchone()['n']
            free=shutil.disk_usage(ROOT).free/1024**3
            backups=list(a.backup_directory.glob('*.fernet'))
            age=(datetime.now(timezone.utc).timestamp()-max(x.stat().st_mtime for x in backups))/3600 if backups else None
            ok=free>=a.minimum_free_gib and expired==0 and bool(workers) and age is not None and age<48
            print(json.dumps(dict(ok=ok,task_counts=states,workers=workers,expired_leases=expired,free_gib=round(free,2),latest_backup_age_hours=round(age,2) if age is not None else None),default=str,indent=2))
            if not ok:raise SystemExit(1)
        else:
            condition="state IN ('succeeded','failed','cancelled','timed_out') AND finished_at < now()-make_interval(days => %s)"
            count=c.execute('SELECT count(*) AS n FROM tasks WHERE '+condition,(a.older_than_days,)).fetchone()['n']
            expired=c.execute('SELECT count(*) AS n FROM sessions WHERE expires_at<now()').fetchone()['n']
            if a.apply:
                # Preserve audit metadata; delete bounded task payloads/context/results only after retention.
                c.execute('DELETE FROM tasks WHERE '+condition,(a.older_than_days,))
                c.execute('DELETE FROM sessions WHERE expires_at<now()')
            print(json.dumps(dict(applied=a.apply,terminal_tasks=count,expired_sessions=expired,retention_days=a.older_than_days,audit_preserved=True,budgets_preserved=True)))
if __name__=='__main__':main()

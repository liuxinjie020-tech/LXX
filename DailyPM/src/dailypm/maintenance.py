from __future__ import annotations

import argparse
import os

from .db import Database
from .retention import delete_user_content,purge_old_events


def main() -> None:
    parser=argparse.ArgumentParser(description="DailyPM local data maintenance")
    parser.add_argument("--delete-user-id")
    parser.add_argument("--purge-events-days",type=int)
    args=parser.parse_args()
    db=Database(os.getenv("DATABASE_PATH","dailypm.sqlite3"))
    if args.delete_user_id:
        answer=input(f"Permanently delete local content for user {args.delete_user_id}? Type DELETE to confirm: ")
        if answer!="DELETE":
            print("Cancelled")
            return
        counts=delete_user_content(db,args.delete_user_id)
        print("Deleted records:",counts)
    if args.purge_events_days:
        print("Purged old event records:",purge_old_events(db,args.purge_events_days))
    if not args.delete_user_id and not args.purge_events_days: parser.print_help()

if __name__=="__main__": main()

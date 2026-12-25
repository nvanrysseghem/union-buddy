"""What the My time off page will show, read from the real index.

    ./check timeoff

Run it after loading a new book and before deploying. A part that is not
read whole is left off the page, and this says which one and why.
"""
import sys
from datetime import datetime

import main
import time_off


def show(page, out=print):
    """Print a built page. True if every part of it is there."""
    listed, earned = page["holidays"], page["hours"]
    if listed:
        days = listed["days"]
        out(f"\n  HOLIDAYS   {len(days)} still to come, "
            f"p. {listed['page']}")
        for d in days:
            out(f"    {d['date']}  {d['name']}")
    if earned:
        out(f"\n  HOURS      {len(earned['rows'])} bands, "
            f"p. {earned['page']}")
        for r in earned["rows"]:
            out(f"    {r['band']:<28}{r['vacation']:>5g} vacation"
                f"{r['paa']:>5g} PAA")
    if page["shares"]:
        rows = page["shares"]["rows"]
        out(f"\n  SHORT YEAR {len(rows)} steps, {rows[0]['periods']} = "
            f"{rows[0]['percent']} down to {rows[-1]['periods']} = "
            f"{rows[-1]['percent']}, p. {page['shares']['page']}")
    if page["year"]:
        out(f"\n  THIS YEAR  {' to '.join(page['year']['eligibility'])}, "
            f"p. {page['year']['page']}")
    out("")
    missing = [n for n in ("holidays", "hours", "shares", "year")
               if not page[n]]
    for s in page["sections"]:
        out(f"  ({s['number']}) {s['title']}: {len(s['text'])} characters")
    if missing:
        out(f"\n  NOT READ: {', '.join(missing)}. The reason is printed "
            f"above.\n  The page will leave that out and say so. Send this "
            f"to Claude before deploying.\n")
        return False
    out("\n  ALL READ. Compare it with the book, then deploy.\n")
    return True


if __name__ == "__main__":
    sys.exit(0 if show(time_off.build(
        main.time_off_sections(), datetime.now(main.PLANT_TZ).date(),
        main.log)) else 1)

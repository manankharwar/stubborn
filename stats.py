"""Did it really get better? Reads every try and answers with plain numbers: python stats.py"""
import json
import os

from stubborn.store import Store


def share(rows):
    rows = [r for r in rows if r["ok"] is not None]
    good = sum(bool(r["ok"]) and not r["bumped"] for r in rows)
    return good, len(rows)


def line(name, rows):
    good, n = share(rows)
    print(f"{name:34s}{good:4d} of {n:4d}" + (f"   {good / n:.0%}" if n else ""))


if __name__ == "__main__":
    store = Store(uri=os.environ.get("MONGODB_URI"))
    rows = store.all()
    grips = [g["name"] for g in json.load(open("config.json"))["grips"]]
    print(f"Memory: {store.status}\n")
    line("Clean pulls, all tries", rows)
    if len(rows) >= 40:
        line("First 20 tries", rows[:20])
        line("Last 20 tries", rows[-20:])
    print()
    for h in sorted({r["hole"] for r in rows}):
        line(f"Hole {h}", [r for r in rows if r["hole"] == h])
    print()
    for c, name in ((True, "Neighbour still in"), (False, "No neighbour")):
        line(name, [r for r in rows if r["crowded"] == c])
    print()
    for i, name in enumerate(grips):
        line(f"Grip: {name}", [r for r in rows if r["grip"] == i])

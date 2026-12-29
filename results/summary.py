"""Works out every number in the README from the raw files.    python results/summary.py"""
import csv
import os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))


def rows(name):
    with open(os.path.join(HERE, name), newline="") as f:
        return list(csv.DictReader(f))


real = rows("real_tries.csv")
print("REAL ROBOT")
print(f"  all saved tries     {sum(r['came_out'] == '1' for r in real)} out in {len(real)}")
film = [r for r in real if r["run"] == "video"]
board, clear = [], set()
for r in film:                                        # until every hole has been cleared once
    board.append(r)
    clear |= {r["hole"]} if r["came_out"] == "1" else set()
    if len(clear) == 10:
        break
print(f"  the board of ten    {len(clear)} out in {len(board)} tries, missed at holes "
      + " and ".join(r["hole"] for r in board if r["came_out"] == "0"))

sim, out_of = rows("simulated_tries.csv"), 90         # nine tables with ten plugs for each error
print("\nSIMULATION: how wrong can the teaching be?")
left = defaultdict(int)
for r in rows("simulated_tables.csv"):
    left[int(r["teaching_error_mm"])] += int(r["left_in_the_board"])
print("  off     first try   out in the end   pulled out by the arm   in the box")
levels = defaultdict(list)
for r in sim:
    levels[int(r["teaching_error_mm"])].append(r)
for mm, tries in sorted(levels.items()):
    seen, first = set(), 0
    for r in tries:
        key = (r["table"], r["hole"])
        first += key not in seen and r["camera_says_out"] == "1"
        seen.add(key)
    out = sum(r["really_out"] == "1" for r in tries)
    box = sum(r["really_out"] == "1" and r["in_the_box"] == "1" for r in tries)
    print(f"  {mm} mm    {first / out_of:6.0%}         {1 - left[mm] / out_of:6.0%}              {out / out_of:6.0%}            {box / out_of:6.0%}")
wrong = sum(r["camera_says_out"] not in ("unsure", r["really_out"]) for r in sim)
print(f"  {len(sim)} tries. The camera was wrong {wrong} times and not sure {sum(r['camera_says_out'] == 'unsure' for r in sim)} times")

print("\nSIMULATION: does learning help?")
for brain in ("learning", "fixed"):
    part = [r for r in rows("learning.csv") if r["brain"] == brain]
    print(f"  {brain:9s} missed {sum(int(r['missed']) for r in part)}, left {sum(int(r['left_behind']) for r in part)} of {10 * len(part)} plugs")

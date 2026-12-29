"""What to pull next, and how. Learned from every try the robot has ever made.

For each hole the robot has a few ways to grip (see "grips" in config.json). It estimates the
chance that each one works, then takes the best. An estimate starts as a guess, moves toward what
worked on similar holes, and then toward what worked on this exact hole. So one miss is enough to
make it try something else, and a grip that keeps working is kept.
"""
import hashlib
import json

GUESS = 0.85            # before any data
CROWDED = 0.20          # a full neighbour makes it harder, until data says otherwise
LATER_GRIPS = 0.04      # small preference for the grip that was taught


def fingerprint(poses, hole, grips):
    """Changes when a hole is taught again, so old tries stop counting for it."""
    taught = [poses.data[n]["joints"] for n in (f"hole{hole}_in", f"hole{hole}_above", "grip_closed")]
    text = json.dumps([[sorted((k, round(v, 3)) for k, v in q.items()) for q in taught], grips], sort_keys=True)
    return hashlib.sha1(text.encode()).hexdigest()[:10]


class Brain:
    def __init__(self, grips, pairs, setups=None, history=()):
        self.grips, self.setups = grips, setups or {}
        self.near = {}
        for a, b in pairs:
            self.near.setdefault(a, set()).add(b)
            self.near.setdefault(b, set()).add(a)
        self.own, self.shared = {}, {}
        self.used = sum(self.learn(t) for t in history)

    def learn(self, t):
        """Take in one try. Returns False if it says nothing about today's setup."""
        if t.get("ok") is None or not 0 <= t.get("grip", -1) < len(self.grips):
            return False
        if t["hole"] in self.setups and t.get("setup") != self.setups[t["hole"]]:
            return False
        good = bool(t["ok"]) and not t.get("bumped")
        for table, key in ((self.own, (t["hole"], t["crowded"], t["grip"])),
                           (self.shared, (t["crowded"], t["grip"]))):
            n, s = table.get(key, (0, 0))
            table[key] = (n + 1, s + good)
        return True

    def crowded(self, hole, full):
        return any(b in full for b in self.near.get(hole, ()))

    def chance(self, hole, crowded, grip):
        guess = GUESS - CROWDED * crowded - LATER_GRIPS * grip
        n, s = self.shared.get((crowded, grip), (0, 0))
        similar = (s + 6 * guess) / (n + 6)
        n, s = self.own.get((hole, crowded, grip), (0, 0))
        return (s + 2 * similar) / (n + 2)

    def best_grip(self, hole, full):
        c = self.crowded(hole, full)
        return max(range(len(self.grips)), key=lambda g: self.chance(hole, c, g))

    def choose(self, full, allowed):
        """The plug most likely to come out cleanly. Returns None or a dict that explains itself."""
        options = []
        for h in sorted(set(full) & set(allowed)):
            g, c = self.best_grip(h, full), self.crowded(h, full)
            options.append({"hole": h, "grip": g, "crowded": c, "chance": self.chance(h, c, g)})
        if not options:
            return None
        pick = max(options, key=lambda o: (round(o["chance"], 4), -o["hole"]))
        pick["options"] = {o["hole"]: round(o["chance"], 3) for o in options}
        pick["why"] = self._why(pick, full)
        return pick

    def _why(self, o, full):
        text = f"Hole {o['hole']} has the best chance, about {o['chance']:.0%}."
        n, s = self.own.get((o["hole"], o["crowded"], o["grip"]), (0, 0))
        if o["crowded"]:
            text += " Its neighbour is still in, so this one is tight."
        elif self.near.get(o["hole"]):
            text += " Its neighbour is gone, so there is room."
        if n:
            text += f" This grip worked {s} of {n} times here."
        elif o["grip"]:
            text += " The usual grip has been missing, so I'm trying another one."
        return text + f" Grip: {self.grips[o['grip']]['name']}."

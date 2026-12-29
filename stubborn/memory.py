"""What the robot remembers about you between games."""
import json
import os


class Memory:
    def __init__(self, path="memory.json", holes=10):
        self.path = path
        self.d = {"plugged": [0] * holes, "saves": 0, "help": 0, "rounds": 0}
        if os.path.exists(path):
            with open(path) as f:
                old = json.load(f)
            if len(old.get("plugged", [])) == holes:
                self.d.update(old)

    def plugged(self, hole):
        self.d["plugged"][hole] += 1
        self._save()

    def saved(self):
        self.d["saves"] += 1
        self._save()

    def needed_help(self):
        self.d["help"] += 1
        self._save()

    def round_done(self):
        self.d["rounds"] += 1
        self._save()

    def favourite(self, at_least=3):
        """The hole you fill most, or None until there is a clear one."""
        p = self.d["plugged"]
        top = max(p)
        if top < at_least or p.count(top) > 1:
            return None
        return p.index(top)

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.d, f, indent=2)
        os.replace(tmp, self.path)

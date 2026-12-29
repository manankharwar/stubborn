"""Every try, kept forever. A local file is always written. MongoDB gets a copy when it's set up.

Set MONGODB_URI in the shell to turn MongoDB on. It holds a password, so never commit it. The robot
never waits for the internet: writes happen in the background, and anything that didn't arrive is
sent again at the next start.
"""
import json
import os
import queue
import threading


class Store:
    def __init__(self, path="tries.jsonl", uri=None, collection=None):
        self.path, self.rows, self.errors = path, {}, 0
        if os.path.exists(path):
            with open(path) as f:
                line = "\n"
                for line in f:
                    try:
                        row = json.loads(line)
                        self.rows[row["_id"]] = row
                    except (ValueError, KeyError):
                        pass                              # a half written line after a power cut
            if not line.endswith("\n"):
                with open(path, "a") as f:
                    f.write("\n")                         # so the next try starts on its own line
        self.col, self.status = collection, "this Pi only"
        self.q = queue.Queue()
        if self.col is None and uri:
            try:
                from pymongo import MongoClient
                self.col = MongoClient(uri, serverSelectionTimeoutMS=4000)["stubborn"]["tries"]
            except Exception as e:                        # a typo in the address must not stop the robot
                self._trouble(e)
        if self.col is not None:
            self._sync()

    def _trouble(self, e):
        self.errors += 1
        self.status = f"this Pi only (MongoDB: {type(e).__name__})"     # never print the address itself

    def _sync(self):
        try:
            remote = {r["_id"]: r for r in self.col.find({})}
        except Exception as e:
            self._trouble(e)
            self.col = None
            return
        for i, r in remote.items():
            if i not in self.rows:
                self._write(r)
        self.status = "MongoDB"
        threading.Thread(target=self._work, daemon=True).start()
        for i, r in list(self.rows.items()):
            if i not in remote:
                self.q.put(r)

    def _write(self, row):
        self.rows[row["_id"]] = row
        with open(self.path, "a") as f:
            f.write(json.dumps(row) + "\n")

    def add(self, row):
        self._write(row)
        if self.col is not None:
            self.q.put(row)

    def _work(self):
        while True:
            row = self.q.get()
            try:
                self.col.replace_one({"_id": row["_id"]}, row, upsert=True)
                self.status = "MongoDB"
            except Exception as e:
                self._trouble(e)
            finally:
                self.q.task_done()

    def all(self):
        return sorted(self.rows.values(), key=lambda r: r["t"])

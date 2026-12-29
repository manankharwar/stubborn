"""The live page: what the robot sees, what it plans, and what it has learned. Good for filming."""
import secrets
import threading
from http.server import ThreadingHTTPServer

import cv2

from .page import handler, my_address

PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Stubborn</title>
<style>
*{box-sizing:border-box}body{margin:0;padding:24px;font:16px system-ui,sans-serif;background:#10151c;color:#e8edf3}
h1{font-size:26px;margin:0}#top{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:16px}
#top span{color:#9fb0c3}main{display:grid;grid-template-columns:3fr 2fr;gap:20px}
@media(max-width:900px){main{grid-template-columns:1fr}}
.box{background:#18202a;border-radius:12px;padding:16px}#cam{position:relative}#cam img{width:100%;display:block;border-radius:8px;min-height:200px}
.h{position:absolute;transform:translate(-50%,-50%);border:3px solid #5b6b7d;border-radius:50%;aspect-ratio:1}
.h b{position:absolute;left:50%;top:100%;transform:translate(-50%,3px);font-size:14px;background:#10151ccc;padding:0 5px;border-radius:5px;white-space:nowrap}
.full{border-color:#ffb454}.go{border-color:#4cd08a;box-shadow:0 0 0 5px #4cd08a55}.stuck{border-color:#ff6b6b}
#why{font-size:21px;line-height:1.4;min-height:88px}.lab{color:#9fb0c3;font-size:14px;margin:0 0 6px}
.row{display:grid;grid-template-columns:64px 1fr 46px;gap:8px;align-items:center;margin:5px 0;font-size:15px}
.bar{height:12px;background:#0d1218;border-radius:6px;overflow:hidden}.bar i{display:block;height:100%;background:#6aa9ff}.best i{background:#4cd08a}
#nums{display:flex;gap:28px;margin-bottom:14px}#nums b{display:block;font-size:34px}svg{width:100%;height:130px;display:block}
.box+.box{margin-top:16px}</style>
<div id=top><h1>Stubborn</h1><span id=db></span></div>
<main><div><div class=box id=cam><img id=pic alt="The board"></div>
<div class=box><p class=lab>Clean pulls out of the last 10 tries. Top line 100%, bottom line 0%</p><svg id=curve viewBox="0 0 600 130" preserveAspectRatio=none></svg></div></div>
<div><div class=box><p class=lab id=phase></p><div id=why></div></div>
<div class=box><div id=nums><div><b id=out></b>out</div><div><b id=tries></b>tries today</div><div><b id=all></b>tries remembered</div></div>
<p class=lab>Chance of a clean pull, right now</p><div id=bars></div></div></div></main>
<script>
const $=i=>document.getElementById(i),el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const P={starting:'Starting',waiting:'Watching',pulling:'Pulling',checking:'Checking',learned:'Learned'};let shot=-1;
async function tick(){try{const s=await(await fetch('state')).json();
$('phase').textContent=P[s.phase]||s.phase;$('why').textContent=s.text;$('db').textContent='Memory: '+s.db;
$('out').textContent=s.out;$('tries').textContent=s.tries;$('all').textContent=s.remembered;
if(s.shot!=shot){shot=s.shot;$('pic').src='board.jpg?'+shot}
document.querySelectorAll('.h').forEach(e=>e.remove());
for(const h of s.holes){const e=el('div','h'+(h.full?' full':'')+(h.target?' go':'')+(h.stuck?' stuck':''));
e.style.left=h.x+'%';e.style.top=h.y+'%';e.style.width=h.r+'%';e.append(el('b','',h.n));$('cam').append(e)}
const b=$('bars');b.replaceChildren();const o=s.holes.filter(h=>h.chance!=null).sort((a,b)=>b.chance-a.chance);
if(!o.length)b.append(el('p','lab','Nothing to pull.'));
for(const h of o){const r=el('div','row'+(h.target?' best':'')),k=el('div','bar'),i=el('i');i.style.width=h.chance*100+'%';k.append(i);r.append(el('span','','Hole '+h.n),k,el('span','',Math.round(h.chance*100)+'%'));b.append(r)}
const c=s.curve,g=$('curve');g.replaceChildren();const N='http://www.w3.org/2000/svg';
for(const y of [10,65,120]){const l=document.createElementNS(N,'line');for(const[a,v]of Object.entries({x1:0,x2:600,y1:y,y2:y,stroke:'#2a3644'}))l.setAttribute(a,v);g.append(l)}
if(c.length>1){const p=document.createElementNS(N,'polyline');p.setAttribute('points',c.map((v,i)=>(i*600/(c.length-1)).toFixed(1)+','+(120-v*110).toFixed(1)).join(' '));p.setAttribute('fill','none');p.setAttribute('stroke','#4cd08a');p.setAttribute('stroke-width',3);p.setAttribute('vector-effect','non-scaling-stroke');g.append(p)}
}catch(e){$('phase').textContent='Lost the robot. Trying again.'}setTimeout(tick,300)}tick();
</script>"""


def curve(rows, window=10):
    """Share of clean pulls over the last ten tries, one point per try."""
    good = [bool(r["ok"]) and not r["bumped"] for r in rows if r["ok"] is not None]
    return [round(sum(good[max(0, i - window + 1):i + 1]) / min(window, i + 1), 3)
            for i in range(min(window, len(good)) - 1, len(good))] if good else []


class Live:
    def __init__(self, game, spots, port=8001, host="", film=None):
        self.film = film                                 # the big page for the camera, see film.py
        self.g, self.spots, self.lock = game, spots, threading.Lock()
        self.s = {"phase": "starting", "full": set(), "pick": None}
        self.jpg, self.size, self.shot = b"", (1, 1), 0
        self.key = secrets.token_urlsafe(6)
        try:
            self.server = ThreadingHTTPServer((host, port), handler(self, self.key))
        except OSError:                                  # the port is busy, so take any free one
            self.server = ThreadingHTTPServer((host, 0), handler(self, self.key))
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def address(self):
        return f"http://{my_address()}:{self.port}/{self.key}/"

    def __call__(self, phase, full, state, pick, row=None):
        """Called by the game. Never lets a page problem reach the robot."""
        img = self.g.eyes.picture
        jpg = cv2.imencode(".jpg", img)[1].tobytes() if img is not None else b""
        with self.lock:
            self.s = {"phase": phase, "full": set(full), "pick": pick, "row": row}
            self.jpg, self.shot = jpg, self.shot + 1
            self.size = (img.shape[1], img.shape[0]) if img is not None else (1, 1)

    def text(self, s):
        p, r = s["pick"], s.get("row")
        if s["phase"] == "learned" and r:
            name = self.g.cfg["grips"][r["grip"]]["name"]
            if r["ok"] is None:
                return f"I couldn't see hole {r['hole']} well enough to judge."
            if not r["ok"]:
                return f"Missed hole {r['hole']} with the grip \"{name}\". I'll remember that."
            return f"Hole {r['hole']} came out in {r['seconds']:.0f} seconds. Grip: {name}."
        if p:
            return p["why"]
        if s["phase"] == "waiting":
            return "I can't get the rest. Please help." if s["full"] & self.g.blocked else "All clear. I'm watching."
        return "Waking up."

    def state(self):
        with self.lock:
            s, shot, (w, h) = self.s, self.shot, self.size
        g, p, holes = self.g, s["pick"], []
        busy = s["phase"] in ("pulling", "checking")
        for i, (x, y, r) in enumerate(self.spots, 1):
            c = None
            if i in s["full"] and i in g.holes and i not in g.blocked:
                crowded = g.brain.crowded(i, s["full"])
                c = round(g.brain.chance(i, crowded, g.brain.best_grip(i, s["full"])), 3)
            holes.append({"n": i, "x": 100 * x / w, "y": 100 * y / h, "r": 200 * r / w, "full": i in s["full"],
                          "chance": c, "target": bool(busy and p and p["hole"] == i), "stuck": i in g.blocked})
        rows = g.store.all()
        return {"phase": s["phase"], "text": self.text(s), "holes": holes, "out": g.out, "tries": g.tries,
                "remembered": len(rows), "db": g.store.status, "curve": curve(rows)[-200:], "shot": shot}

    def get(self, name):
        if self.film and (found := self.film.get(name, self)):
            return found
        if name == "":
            return PAGE.encode(), "text/html; charset=utf-8"
        if name == "state":
            return self.state(), "json"
        if name == "board.jpg" and self.jpg:
            return self.jpg, "image/jpeg"
        return None

    def post(self, name, data):
        return None

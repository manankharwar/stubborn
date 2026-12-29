"""Set up the camera from a web page, so it works on a Raspberry Pi with no screen.

    python look.py          then open the address it prints, on a laptop on the same Wi-Fi

Four photos and one click per hole. The page says what to do at each step.
"""
import json
import os
import secrets
import threading
from http.server import ThreadingHTTPServer

import cv2

from stubborn.page import handler, my_address
from stubborn.vision import EMPTY, FULL, Camera, HoleWatcher, far, patch, photo_sets, size_holes

PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Stubborn camera</title>
<style>body{font:18px system-ui;margin:16px;background:#fff;color:#111}img{width:100%;display:block}#w{position:relative;max-width:1100px}
#w b{position:absolute;transform:translate(-50%,-50%);background:#0b57d0;color:#fff;border-radius:50%;width:26px;height:26px;font-size:15px;display:grid;place-items:center;pointer-events:none}
button{font:inherit;padding:10px 16px;margin:0 8px 12px 0}#say{font-weight:600;margin:0 0 12px;white-space:pre-line}</style>
<p id=say></p><button id=go></button><button id=same hidden>Same holes as last time</button><button id=again>Start again</button><div id=w><img id=v></div>
<script>
const N=__N__,$=i=>document.getElementById(i),say=t=>$('say').textContent=t,go=$('go'),v=$('v');
const odd=[],even=[];for(let i=1;i<=N;i++)(i%2?odd:even).push(i);
let step=0,clicks=[],live=true,src='live',known=__KNOWN__;
const post=async(u,b)=>{const r=await fetch(u,{method:'POST',body:JSON.stringify(b||{})});if(!r.ok)throw Error('The Pi said no. Look at its window.');return r.json()};
function tick(){if(live)v.src=src+'?'+Date.now();else setTimeout(tick,200)}
v.onload=()=>setTimeout(tick,150);v.onerror=()=>setTimeout(tick,800);
function marks(){document.querySelectorAll('#w b').forEach(e=>e.remove());clicks.forEach((c,i)=>{const e=document.createElement('b');e.textContent=i+1;e.style.left=100*c[2]+'%';e.style.top=100*c[3]+'%';$('w').append(e)})}
function show(){go.hidden=false;$('same').hidden=step!=1||!known;live=true;src='live';marks();
 if(step==0){clicks=[];marks();say('1 of 5. Take every plug OUT. Arm and hands out of the picture.');go.textContent='Save: all empty'}
 if(step==1){say('2 of 5. Click the middle of hole 1.');go.hidden=true;live=false;v.src='empty.png?'+Date.now()}
 if(step==2){say('3 of 5. Put a plug in EVERY hole. Do not move the camera.');go.textContent='Save: all full'}
 if(step==3){say('4 of 5. Take OUT holes '+even.join(', ')+'. Leave '+odd.join(', ')+' in.');go.textContent='Save: odd holes full'}
 if(step==4){say('5 of 5. Now swap. Only holes '+even.join(', ')+' are full.');go.textContent='Save: even holes full'}
 if(step==5){go.hidden=true;src='check';clicks=[];marks()}}
go.onclick=async()=>{try{go.disabled=true;const bad=await post('save/'+{0:'empty',2:'full',3:'odd',4:'even'}[step]);
 if(bad.length)return say('NOT SAVED YET. '+bad.join('\\n')+'\\nFix that, hands away, then press the button again.');step++;show();
 if(step==5){const r=await post('test');say(r.map((c,i)=>'Hole '+(i+1)+': '+c+(c>=8?' good':'  TOO WEAK. Check the light, then Start again')).join('\\n')+'\\nNow put plugs in and out. Green is full, red is empty, yellow is not sure.')}}
 catch(e){say(e.message)}finally{go.disabled=false}};
$('same').onclick=()=>{step=2;show();tick()};
$('again').onclick=()=>{step=0;show()};
v.onclick=async e=>{if(step!=1)return;const b=v.getBoundingClientRect(),x=(e.clientX-b.left)/b.width,y=(e.clientY-b.top)/b.height;
 clicks.push([Math.round(x*v.naturalWidth),Math.round(y*v.naturalHeight),x,y]);marks();
 if(clicks.length<N)return say('2 of 5. Click the middle of hole '+(clicks.length+1)+'.');
 try{await post('holes',clicks.map(c=>c.slice(0,2)));known=true;step=2;show();tick()}catch(e){say(e.message)}};
show();tick();
</script>"""


class Setup:
    def __init__(self, camera, n):
        self.camera, self.n, self.lock, self.eyes = camera, n, threading.Lock(), None

    def frame(self):
        with self.lock:
            return self.camera.frame()

    @staticmethod
    def holes():
        if not os.path.exists("holes.json"):
            return []
        with open("holes.json") as f:
            return json.load(f)

    def wrong(self, name, img):
        """Which holes do not show what this photo should show? A photo taken too early ruins everything after it."""
        if name == "empty":
            return []
        holes, want = self.holes(), photo_sets(self.n)[name]
        ref = {k: [patch(cv2.imread(k + ".png"), h) for h in holes] for k in ("empty", "full") if k != name}
        need_plug, take_out = [], []
        for i, h in enumerate(holes):
            p = patch(img, h)
            from_empty = far(p, ref["empty"][i])
            if want[i] and (from_empty < 8 or ("full" in ref and from_empty * 1.5 < far(p, ref["full"][i]))):
                need_plug.append(i + 1)
            if not want[i] and far(p, ref["full"][i]) * 1.5 < from_empty:
                take_out.append(i + 1)
        out = [f"{words} {', '.join(map(str, h))}." for words, h in
               (("I see no plug in", need_plug), ("I still see a plug in", take_out)) if h]
        if name == "full" and out:
            out.append("If the plugs are in, the first photo was wrong. Then press Start again.")
        return out

    def check(self):
        img, w = self.frame(), self.eyes or HoleWatcher.load()
        self.eyes = w
        for i, ((x, y, r), s) in enumerate(zip(w.holes, w.look(img)), 1):
            colour = {FULL: (0, 170, 0), EMPTY: (0, 0, 230)}.get(s, (0, 200, 255))
            cv2.rectangle(img, (x - r, y - r), (x + r, y + r), colour, 3)
            cv2.putText(img, str(i), (x - r, y - r - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.7, colour, 2)
        return img

    def get(self, name):
        if name == "":
            known = "true" if len(self.holes()) == self.n else "false"
            return PAGE.replace("__N__", str(self.n)).replace("__KNOWN__", known).encode(), "text/html; charset=utf-8"
        if name == "empty.png" and os.path.exists(name):
            with open(name, "rb") as f:
                return f.read(), "image/png"
        if name in ("live", "check"):
            return cv2.imencode(".jpg", self.frame() if name == "live" else self.check())[1].tobytes(), "image/jpeg"
        return None

    def post(self, name, data):
        if name[:5] == "save/" and name[5:] in photo_sets(self.n):
            self.eyes, img = None, self.frame()
            bad = self.wrong(name[5:], img)
            if not bad:
                cv2.imwrite(name[5:] + ".png", img)
            return bad, "json"
        if name == "holes" and len(data) == self.n:
            with open("holes.json", "w") as f:
                json.dump(size_holes(data), f)
            return True, "json"
        if name == "test":
            self.eyes = HoleWatcher.load()
            return [round(c) for c in self.eyes.contrast()], "json"
        return None


if __name__ == "__main__":
    with open("config.json") as f:
        cfg = json.load(f)
    key = secrets.token_urlsafe(6)
    server = ThreadingHTTPServer(("", 8000), handler(Setup(Camera(cfg["camera"]), cfg["holes"]), key))
    print(f"Open this on your laptop:  http://{my_address()}:8000/{key}/\nPress Ctrl+C here when you are done.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass

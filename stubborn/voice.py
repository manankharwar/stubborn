"""The attitude. Uses the voice already built into the computer, so it works offline."""
import random
import shutil
import subprocess
import sys

LINES = {
    "start": ["I like my holes empty. Keep it that way.", "This board was clean. Please don't."],
    "plugged": ["Really? Again?", "No. Not in there.", "I just emptied that.",
                "You had one job. It was nothing.", "That was not an invitation."],
    "many": ["{count} plugs? Now you're just being rude.", "{count} at once. Fine. Watch this."],
    "favourite": ["Hole {hole} again. I knew it.", "You always go for hole {hole}."],
    "out": ["Out. {left} to go.", "Gone. {left} left.", "Next."],
    "clear": ["All clear. Don't touch it.", "Empty. The way I like it.", "And we're done here."],
    "miss": ["Hold on. Let me try that differently.", "Missed. I'll remember that."],
    "bumped": ["That one was not me. Okay, it was me."],
    "help": ["Okay. I need a hand with hole {hole}.", "Hole {hole} wins this time. Please help."],
    "end": ["{out} plugs out in {tries} tries."],
}


class Voice:
    def __init__(self, on=True, seed=None):
        self.on, self.rng, self.last, self.log = on, random.Random(seed), {}, []

    def say(self, event, **kw):
        options = [x for x in LINES[event] if x != self.last.get(event)] or LINES[event]
        line = self.rng.choice(options)
        self.last[event] = line
        text = line.format(**kw)
        self.log.append(text)
        print(f"  robot: {text}")
        if self.on:
            self._speak(text)
        return text

    @staticmethod
    def _speak(text):
        if sys.platform == "darwin":
            cmd = ["say", text]
        elif sys.platform == "win32":
            safe = text.replace("'", "''")
            cmd = ["powershell", "-NoProfile", "-Command",
                   "Add-Type -AssemblyName System.Speech; "
                   f"(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{safe}')"]
        else:
            exe = shutil.which("espeak-ng") or shutil.which("espeak")
            if not exe:
                return
            cmd = [exe, "-s", "155", text]
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

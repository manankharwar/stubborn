# Stubborn

**A robot arm that hates plugs.** Put one in a hole and it takes it out. Fill all ten and it clears the board, one by one. When it misses, it notices, tries another way, and remembers what worked.

[![tests](https://github.com/manankharwar/stubborn/actions/workflows/tests.yml/badge.svg)](https://github.com/manankharwar/stubborn/actions/workflows/tests.yml) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![License MIT](https://img.shields.io/badge/license-MIT-green)

Built with an SO-101, one webcam and a Raspberry Pi 4 on [Cyberwave](https://cyberwave.com), for the Cyberwave Builders Program, Cohort 3.

**[Film](https://youtu.be/b47OO76x18E)** · **[Results](#results)** · **[How it works, with the math](docs/how-it-works.md)** · **[Run it without a robot](#run-the-simulation)** · **[Run it on a real SO-101](#run-it-on-a-real-so-101)** · **[Raw data](results)**

[![Watch the film on YouTube](docs/video.jpg)](https://youtu.be/b47OO76x18E)

**[Watch the film](https://youtu.be/b47OO76x18E)** (2 minutes 41 seconds)

![Stubborn takes out a plug on the real board, about 3 times faster than real life](docs/stubborn.gif)

*The real robot, about 3 times faster than real life.*

**No robot? You can still run all of it.** The same code plays in a physics simulation, in about two minutes:

```bash
pip install -r requirements-sim.txt
python simulate.py --film
```

## The problem

The simplest way to put a small robot arm to work is to record one move and replay it. If the part then sits a centimetre away, the arm misses, and it misses the same way every time. It never finds out, so a person has to stand there and watch.

Stubborn closes that loop. It looks before every pull and again after it, so it knows what really happened.

## What it does

```mermaid
flowchart LR
    A[Perceive<br/>which holes are full?] --> B[Reason<br/>which plug, which grip?]
    B --> C[Act<br/>pull it through the twin]
    C --> D[Check<br/>did it really come out?]
    D --> E[Learn<br/>save the try]
    E --> A
    D -- 3 misses --> F[Ask a person for help]
```

1. **Perceive.** It waits until your hand is out of the picture. Then it compares a small square around each hole with photos of that hole full and empty. With `d` as the average difference between two pictures, its score is

   $$\text{full} = \frac{d_{\text{empty}}}{d_{\text{empty}} + d_{\text{full}}}$$

   Above 0.6 the hole is full, below 0.4 it is empty, and in between it says it is not sure. Five pictures vote.

2. **Reason.** For each plug and each of three grips (as taught, a bit higher, twist it loose first) it estimates the chance of a clean pull, then takes the best one:

   $$\hat p = \frac{s + 2\bar p}{n + 2} \qquad \bar p = \frac{S + 6p_0}{N + 6}$$

   `s` of `n` tries worked at this hole with this grip, and `S` of `N` on all holes like it. The first guess `p0` is lower when the next hole is still full, so tight plugs wait until there is room.

3. **Act.** The arm comes down 5 mm beside the plug, slides in, closes, and lifts straight up. Then it drops the plug in the box.

4. **Check.** It looks again with the arm out of the way. Closing the fingers is not the same as having the plug.

5. **Learn.** Every try is saved with its hole, grip, expected chance, result and time. The next choice already uses it. After three misses on the same hole it stops and asks for help.

There is no neural network. You can read the reason for every move on its live page, and check the math. The [technical guide](docs/how-it-works.md) goes through every step: the vision, the estimate, the arm geometry, the sagging motors and the physics model.

## Results

**On the real robot**, December 29, 2026:

![The live page during the ten plug run](docs/real.jpg)

| Run | Plugs out | Tries | Time |
|---|---|---|---|
| Six holes, refilled while it played | 10 | 12 | about 22 seconds each |
| **The full board of ten, in one take (the one in the video)** | **10** | **12** | **5 minutes 26 seconds** |

In the ten plug run it missed twice, at holes 3 and 10. Both came out on the next try. A hand touched the table twice, and the video says so on screen:

- One plug came out of its hole but bounced out of the box. A hand put it in the box.
- The first try at hole 10 left the plug half out and leaning. A hand pushed it back in before the second try. So nine plugs came out with no help on the board, and one after a small push.

Over the two nights I saved 57 real tries: 41 came out. That includes the early runs, when I was still correcting the holes. It leaves out the short tests while I taught holes 7 to 10.

**In physics** (`simulate.py`, MuJoCo, the official SO-101 model): how wrong can the teaching be before it fails?

![Some of the 72 simulated tables, each at its own moment](docs/tables.jpg)

*The picture is drawn in Blender from the recorded simulations. Every table is a different run.*

![Success against teaching error](docs/tolerance.jpg)

| How far off each hole was taught | Out on the first try | Out in the end | Landed in the box |
|---|---|---|---|
| 0 mm | 100% | 100% | 100% |
| 1 mm | 100% | 100% | 97% |
| 2 mm | 99% | 99% | 87% |
| 3 mm | 87% | 89% | 62% |
| 4 mm | 71% | 79% | 52% |
| 5 mm | 64% | 78% | 39% |
| 6 mm | 52% | 66% | 33% |
| 7 mm | 42% | 56% | 19% |

Each row is 9 simulated tables with ten plugs each: 72 tables, 720 plugs and 969 tries in total. "Off" is the normal spread of a random error on each axis. "Out in the end" also counts a plug that was knocked out while the arm was pulling another one, which happens from 4 mm on. Run it yourself with `python simulate.py --tolerance 9`.

- **Up to 2 mm, it clears the board.** So `check.py` corrects a hole in whole millimetres, which a person can do by eye.
- **From 3 mm on, trying another grip helps a little**, but it can't make up for a bad lesson.
- **The camera was never wrong** about whether a plug came out. In 24 of the 969 tries it said it was not sure.
- **Out of the hole is not always in the box.** A badly held plug can fall on the way. The camera only checks the hole.

**Does learning help? A little.** I played 20 simulated tables twice, taught 3 mm off, with four boards on each. That is 800 plugs each time. Learning missed 126 times and left 40 plugs behind. A fixed order with the taught grip missed 162 times and left 54. The gain came from 4 of the 20 tables, where another grip worked on a hole that the taught grip kept missing. Run it with `python simulate.py --compare 20 --error 3`.

Every number above can be worked out again from the raw files in [`results`](results): `python results/summary.py`.

## Where Cyberwave fits

```python
cw = Cyberwave()
cw.affect("live")              # "playground" moves only the twin on screen
twin = cw.twin(twin_id=ME)
twin.set_joints(joints)        # 20 times a second. The real arm follows its twin
twin.alerts.create(name="Plug removed", description="Hole 3", ...)
```

- **One word decides if the real arm moves.** With `live`, every move goes through the digital twin, and the Cyberwave driver on the Raspberry Pi moves the real arm to match. With `playground`, only the twin on screen moves. The rest of the program is the same, so a new move can be tried without risk: `python run.py --arm playground --only 3`.
- **No motor code.** This repo has no driver for the servos. Cyberwave handles pairing, calibration and the motors.
- **Teaching by hand.** With a Local Teleop controller, the leader arm shows the robot where each hole is.
- **The twin is the logbook.** Every plug you add, every plug it pulls and every call for help is an alert on the twin, so you can see from anywhere what the robot did.
- **The simulation can drive the same twin.** `python simulate.py --twin` plays a full board in physics while your twin follows in Playground.

The camera, the choices and the learning are this repo's own Python, running on the Pi.

## Run the simulation

It needs Python 3.11 or newer and no hardware. `--film` opens this live page, the same one as on the real robot:

![The live page in the simulation](docs/live.jpg)

```bash
pip install -r requirements-sim.txt

python simulate.py                     # one full board of ten, with the reason for every try
python simulate.py --film              # the same live page as on the real robot
python simulate.py --boards 5          # keep refilling the board and watch the chances change
python simulate.py --error 4           # teach every hole worse, and watch it miss
python simulate.py --compare 20        # learning against a fixed order, on 20 tables (takes a while)
python simulate.py --tolerance 9       # how wrong can the teaching be? (takes a while)
python simulate.py --twin              # your Cyberwave twin follows (needs a key and your twin in config.json)
```

It is the same game, brain and eyes as on the real robot. Only the arm and the camera are swapped. A plug comes out only when two fingers really squeeze it hard enough, every plug sticks a different amount, and every hole is taught a little wrong on purpose. How sticky the plugs are and how slippery the fingers are is my own guess, so it tests the method, not the exact numbers.

## Run it on a real SO-101

You need an SO-101 paired with Cyberwave, a USB camera that looks down at the board, and ten things worth pulling out.

```bash
pip install -r requirements.txt
cp config.example.json config.json                         # fill in your twin, arm port and camera
read -s CYBERWAVE_API_KEY && export CYBERWAVE_API_KEY      # paste your key, it stays hidden

python teach.py 1 2 3 4 5 6 7 8 9 10    # move the arm by hand once per hole
python tune.py                          # correct for motors that sag, all plugs out
python check.py 1                       # go down slowly and correct a hole by eye, in millimetres
python look.py                          # set up the camera from a web page
python run.py --only 3                  # pull one plug, no camera
python run.py                           # play
python run.py --film                    # the big live page, and it records what the camera saw
python stats.py                         # did it really get better?
```

In Cyberwave, use a Local Teleop controller while you teach and a Keyboard controller while it plays. If `MONGODB_URI` is set, every try is also saved to MongoDB. That part is optional.

`pip install pytest` and then `python -m pytest` runs the tests. `python rehearse.py` plays against a made up table, with no robot and no physics, in a few seconds.

## Honest limits

- A person teaches it where the holes are. If the board moves, it needs `check.py` or a new lesson.
- It picks from three grips I gave it. It can't invent a new one.
- It works on one board with ten holes. Another board needs new photos and new lessons.
- A hard shadow across a hole can make it unsure. Then it waits instead of guessing.
- It does not stop if a hand comes back in the middle of a move. Keep the power switch close.

## What is in here

| | |
|---|---|
| `stubborn/game.py` | the whole loop: see, decide, act, check, learn |
| `stubborn/vision.py` | is this hole full or empty? |
| `stubborn/brain.py` | which plug next, and how |
| `stubborn/arm.py`, `shape.py` | moving through the twin, sag correction, straight lines |
| `stubborn/cloud.py` | alerts on the Cyberwave twin |
| `stubborn/physics.py`, `simulate.py` | the same table in MuJoCo |
| `stubborn/show.py`, `film.py`, `page.py` | the live pages and the recording |
| `teach.py`, `tune.py`, `check.py`, `nudge.py`, `look.py` | setting up the real robot |
| `results/` | every saved try, real and simulated, and the script that adds them up |
| `tests/` | 63 tests, most of them against a pretend table |

## Credits

The SO-101 model in `so101/` comes from [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie) (Apache 2.0, licence included). Everything else is MIT.

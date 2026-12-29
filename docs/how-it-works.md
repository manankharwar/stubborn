# How it works

This is the technical side of [Stubborn](../README.md). Every section names the file it describes.

```mermaid
flowchart TB
    subgraph Pi["Raspberry Pi 4"]
        CAM["Camera, looking down"] --> EYES["Eyes<br/>vision.py"]
        EYES --> GAME["Game loop<br/>game.py"]
        GAME <--> BRAIN["Brain<br/>brain.py"]
        BRAIN <--> STORE["Every try<br/>store.py"]
        GAME --> ARM["Arm and geometry<br/>arm.py, shape.py"]
        GAME --> PAGE["Live page<br/>show.py, film.html"]
    end
    subgraph CW["Cyberwave"]
        TWIN["Digital twin"]
        LOG["Alerts"]
    end
    ARM -- "joint targets, 20 Hz" --> TWIN
    GAME -- "added, removed, needs help" --> LOG
    TWIN --> DRIVER["Cyberwave driver"] --> SO101["Real SO-101"]
    SIM["MuJoCo table<br/>physics.py"] -. "takes the place of the arm and the camera" .-> GAME
```

## 1. Is the hole full or empty? (`vision.py`)

**Wait for a still picture.** Each frame is blurred, shrunk to 160 x 120 and compared with the one before. A frame counts as still when fewer than 0.3% of its pixels changed. The robot only looks after enough still frames in a row, so a hand in the picture makes it wait.

**Compare with four photos.** Setup takes four pictures: all empty, all full, odd holes full, even holes full. So every hole is seen full and empty, with the plug next to it both in and out. That matters because plugs are tall and lean into the square of their neighbour.

The square around a hole is shrunk to 24 x 24 pixels and scaled by its own brightness, so a soft shadow changes little:

$$p = 110\,\frac{x}{\bar x + 15} - 95$$

The distance `d` between two squares is the mean absolute difference. The score uses the closest empty photo and the closest full photo:

$$\text{full} = \frac{d_{\text{empty}}}{d_{\text{empty}} + d_{\text{full}}}$$

| Score | Answer |
|---|---|
| above 0.6 | full |
| below 0.4 | empty |
| in between, or far from every photo | not sure |

Five pictures vote, and an answer needs more than half of them. "Not sure" is a real answer: the robot looks once more instead of guessing.

## 2. Which plug, and which grip? (`brain.py`)

The robot has three grips: as taught, a bit higher, and twist it loose first. For every full hole it estimates the chance of a clean pull with each grip. A clean pull means the plug came out and no neighbour came with it.

It starts from a guess, moves toward what worked on similar holes, and then toward what worked on this exact hole:

$$p_0 = 0.85 - 0.20\,c - 0.04\,g \qquad \bar p = \frac{S + 6p_0}{N + 6} \qquad \hat p = \frac{s + 2\bar p}{n + 2}$$

- `c` is 1 when the close neighbour is still in, and `g` is the number of the grip (0, 1, 2)
- `S` of `N` tries worked on all holes in the same situation with this grip
- `s` of `n` tries worked on this hole

Then it takes the hole and grip with the highest chance.

**Why this and not a neural network?** There are only a few dozen tries. With so little data, counting and pulling the estimate toward a sensible guess is hard to beat, and it can explain itself. One miss is enough to make another grip more likely, and one lucky pull doesn't make it overconfident.

**Tight plugs wait.** Holes 7 and 8 stand close together, and so do 9 and 10. The 0.20 makes the robot start with the easy ones, and a pulled neighbour makes room.

**Old lessons don't count.** Each try is saved with a fingerprint of how the hole was taught. Teach the hole again, and its old tries are ignored.

### An example from the video

After missing hole 10 with "twist it loose first" at 66%, the estimate for that grip fell to 39%. "As taught" was now best at 57%. It used that, and the plug came out. (A hand had pushed the leaning plug back in between the two tries.)

## 3. Getting the fingers around it (`game.py`, `shape.py`)

A person moves the arm to each hole once. That gives two poses: gripping the plug, and above it. Everything else is worked out from those with the arm's geometry.

1. **Come down beside it.** One finger is fixed and touches the plug when the grip is taught, so there is no room for it on the way down. The arm comes down 5 mm to that finger's side.
2. **Slide in** at the bottom.
3. **Close**, and wait for the real arm to catch up.
4. **Lift straight up**, carry, lower into the box, let go.

Moving "5 mm to the side" needs the joint angles for it. `shape.py` holds the SO-101's five joints as a chain of transforms and solves for small moves with damped least squares:

$$\Delta q = J^{\top}\left(JJ^{\top} + \lambda I\right)^{-1} e$$

`e` holds the missing millimetres and the tilt. The gripper's own turn stays as taught. If the wrist reaches its limit, the other joints make up for it. The model is a few millimetres off in absolute terms, but small moves from a taught pose are accurate, and that is all it is used for.

## 4. Motors that sag (`arm.py`, `tune.py`)

This was the hardest part. Small servos hold a load by being slightly off their target. This arm stopped up to 2.9 degrees short, which is about a centimetre at the fingers. That is enough to miss every time.

`tune.py` visits every hole and corrects the command until the arm really arrives:

$$u_{k+1} = u_k + 0.8\,(q_{\text{wanted}} - q_{\text{real}})$$

It does this up to four times and never moves more than 0.12 rad from the taught pose. After that, most holes were 0.2 to 0.5 degrees off, and one stayed at about 1.1.

`tune.py` can't fix a board that has moved. `check.py` can: it goes down slowly in four stops, and a person corrects it by eye in whole millimetres.

## 5. Knowing if it worked

Closing the fingers is not the same as having the plug. So the gripper is never asked. The arm moves out of the way, and the camera looks at the hole again.

| The camera says | What happens |
|---|---|
| empty | it counts, and the estimate goes up |
| full | a miss, and the estimate goes down |
| not sure | it looks once more, and if it still can't tell, the try teaches it nothing |
| a neighbour vanished too | not a clean pull |

After three misses on the same hole it leaves that hole alone and asks for help. When a person has cleared it, it plays on by itself.

## 6. The physics (`physics.py`, `simulate.py`)

The game, the brain and the eyes run unchanged. Only the arm and the camera are swapped.

- **Arm:** the official SO-101 model in MuJoCo, with motors that sag like the real ones.
- **Plugs:** ten separate bodies with rubbery contact, in holes with real walls. Friction holds each one with 1.5 to 4 N, chosen at random. It comes out only if two fingers squeeze it hard enough.
- **Camera:** a rendered picture that goes through the same photos, patches and votes.
- **Lessons:** every hole is taught a little wrong on purpose, with a random error.

What is guessed: how hard the plugs stick and how slippery the fingers are. So the simulation tests the method. It does not predict the real robot's score.

## 7. What went wrong along the way

- **The board moved.** I glued it down, and every hole was off. Correcting sag did not help, because the lesson itself was wrong. That is why `check.py` exists.
- **"Grip tighter" did nothing.** The driver ignores a command outside the joint's range, without an error. So the third grip became "twist it loose first".
- **Plugs bounced out of the box.** The arm now lowers them 90 mm before letting go. One still bounced out in the video.
- **One photo was taken too early.** Every hole then looked the same, full or empty. The setup page now checks each photo before it saves it.

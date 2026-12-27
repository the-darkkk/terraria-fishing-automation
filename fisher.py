"""Terraria fishing bot that works by ear: it listens to what Windows is playing and clicks.

    python fisher.py listen          show every bobber "plop" it hears, never click (F6 = quit)
    python fisher.py run             fish (F5 = start/pause, F6 = quit)
    python fisher.py replay x.wav    run the detector over a recording

The bobber makes the same plop when it lands and when a fish bites, so after a cast
the first plop means "landed" and the next one means "bite".
"""
import argparse
import sys
import time

import numpy as np
from scipy.io import wavfile

from bot import Fisher
from detector import PlopDetector

# audio, game and osd need Windows, so they are imported where they are used


def stamp(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def warn_if_hidden(game):
    if game.exclusive():
        stamp("the game is in exclusive fullscreen, so the on-screen panel is not visible; "
              "switch Terraria to borderless to see it")


def listen():
    import osd
    from audio import Loopback
    from game import QUIT, Game

    game = Game()
    audio = Loopback()
    panel = osd.Osd()
    detector = PlopDetector(audio.rate)
    count, last, warned = 0, "nothing heard yet", False
    print("cast and fish by hand; each plop should show up here. F6 = quit")
    try:
        while not game.pressed(QUIT):
            for _, score in detector.feed(audio.read()):
                count += 1
                last = f"last plop at {time.strftime('%H:%M:%S')}, score {score:.2f}"
                stamp(f"plop (score {score:.2f})")
            if not warned and game.exclusive():
                warn_if_hidden(game)
                warned = True
            panel.show(osd.BLUE, f"LISTENING: {count} plops", last, "never clicks  |  F6 quit")
    finally:
        panel.close()
        audio.close()


def run(titles):
    import osd
    from audio import Loopback
    from game import QUIT, START, Game

    game = Game(titles)
    audio = Loopback()
    panel = osd.Osd()
    detector = PlopDetector(audio.rate)
    note = "hold the rod and aim at the water"

    def log(msg):
        nonlocal note
        note = msg
        stamp(msg)

    fisher = Fisher(log)
    active = False
    print("hold the rod, aim at the water. F5 = start/pause, F6 = quit")
    try:
        while True:
            plop = bool(detector.feed(audio.read()))
            now = time.monotonic()
            if game.pressed(QUIT):
                break
            if game.pressed(START):
                active = not active
                log("started" if active else "paused by you")
                fisher.reset(now)
                if active:
                    warn_if_hidden(game)
            if active and not game.focused():
                stamp(f"active window: {game.title()!r}")
                log("Terraria is not the active window")
                active = False
            if active:
                if fisher.step(now, plop):
                    game.click()
                active = fisher.state != "stopped"
            bites = f"bites: {fisher.catches}"
            if active:
                panel.show(osd.GREEN, "FISHING", fisher.status(now), f"{bites}  |  F5 pause  |  F6 quit")
            elif fisher.state == "stopped":
                panel.show(osd.RED, "STOPPED", note, f"{bites}  |  F5 start  |  F6 quit")
            else:
                panel.show(osd.YELLOW, "PAUSED", note, f"{bites}  |  F5 start  |  F6 quit")
    finally:
        panel.close()
        audio.close()
        stamp(f"done, reeled in {fisher.catches} bites")


def replay(path):
    rate, audio = wavfile.read(path)
    if audio.dtype.kind == "i":
        audio = audio / np.iinfo(audio.dtype).max
    detector = PlopDetector(rate)
    chunk = rate // 50
    for i in range(0, len(audio), chunk):
        for t, score in detector.feed(audio[i:i + chunk]):
            print(f"{t:7.2f}s  plop (score {score:.2f})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("listen")
    sub.add_parser("run").add_argument(
        "--title", action="append", help="start of the game's window title, if not recognised")
    sub.add_parser("replay").add_argument("file")
    args = ap.parse_args()
    try:
        if args.cmd == "replay":
            replay(args.file)
        elif sys.platform != "win32":
            sys.exit("listen and run need Windows")
        elif args.cmd == "listen":
            listen()
        else:
            run(args.title or ["Terraria:", "tModLoader"])
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

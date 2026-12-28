"""Terraria fishing bot that works by ear: it listens to what Windows is playing and clicks.

    python fisher.py listen          show every bobber "plop" it hears, never click (F6 = quit)
    python fisher.py run             fish (F5 = start/pause, F6 = quit)
    python fisher.py replay x.wav    run the detector over a recording

Settings, including the keys, are in config.toml.

The bobber makes the same plop when it lands and when a fish bites, so after a cast
the first plop means "landed" and the next one means "bite".
"""
import argparse
import sys
import time

import numpy as np
from scipy.io import wavfile

import config
from bot import Fisher
from detector import PlopDetector

# audio, game and osd need Windows, so they are imported where they are used


def stamp(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def warn_if_hidden(game):
    if game.exclusive():
        stamp("the game is in exclusive fullscreen, so the on-screen panel is not visible; "
              "switch Terraria to borderless to see it")


def open_all(cfg, log):
    """Return the game window, the sound source, the panel and the detector."""
    import osd
    from game import Game

    keys = [config.key_code(k) for k in (cfg.keys.start_pause, cfg.keys.quit)]
    game = Game(cfg.game.window_titles, cfg.game.processes, keys)
    panel = osd.Osd(cfg.panel.opacity, cfg.panel.top) if cfg.panel.show else osd.NoOsd()
    if cfg.audio.source == "game":
        from game_audio import GameAudio
        audio = GameAudio(game.find_pid, log)
    else:
        from audio import Loopback
        audio = Loopback()
    return game, audio, panel, PlopDetector(audio.rate, cfg.detection.threshold)


def listen(cfg):
    import osd

    game, audio, panel, detector = open_all(cfg, stamp)
    quit_key, quit_name = config.key_code(cfg.keys.quit), cfg.keys.quit.upper()
    count, last, warned = 0, "nothing heard yet", False
    print(f"cast and fish by hand; each plop should show up here. {quit_name} = quit")
    try:
        while not game.pressed(quit_key):
            for _, score in detector.feed(audio.read()):
                count += 1
                last = f"last plop at {time.strftime('%H:%M:%S')}, score {score:.2f}"
                stamp(f"plop (score {score:.2f})")
            if cfg.panel.show and not warned and game.exclusive():
                warn_if_hidden(game)
                warned = True
            panel.show(osd.BLUE, f"LISTENING: {count} plops", last, f"never clicks  |  {quit_name} quit")
    finally:
        panel.close()
        audio.close()


def run(cfg):
    import osd

    start_key, quit_key = config.key_code(cfg.keys.start_pause), config.key_code(cfg.keys.quit)
    start_name, quit_name = cfg.keys.start_pause.upper(), cfg.keys.quit.upper()
    note = "hold the rod and aim at the water"

    def log(msg):
        nonlocal note
        note = msg
        stamp(msg)

    game, audio, panel, detector = open_all(cfg, log)
    fisher = Fisher(cfg.timing, cfg.limits, log)
    active = False
    print(f"hold the rod, aim at the water. {start_name} = start/pause, {quit_name} = quit")
    try:
        while True:
            plop = bool(detector.feed(audio.read()))
            now = time.monotonic()
            if game.pressed(quit_key):
                break
            if game.pressed(start_key):
                active = not active
                log("started" if active else "paused by you")
                fisher.reset(now)
                if active and cfg.panel.show:
                    warn_if_hidden(game)
            if active and not game.focused():
                stamp(f"active window: {game.title()!r}")
                log("Terraria is not the active window")
                active = False
            if active:
                if fisher.step(now, plop):
                    game.click()
                active = fisher.state != "stopped"
            hint = (f"bites: {fisher.catches}  |  {start_name} {'pause' if active else 'start'}"
                    f"  |  {quit_name} quit")
            if active:
                panel.show(osd.GREEN, "FISHING", fisher.status(now), hint)
            elif fisher.state == "stopped":
                panel.show(osd.RED, "STOPPED", note, hint)
            else:
                panel.show(osd.YELLOW, "PAUSED", note, hint)
    finally:
        panel.close()
        audio.close()
        stamp(f"done, reeled in {fisher.catches} bites")


def replay(path, cfg):
    rate, audio = wavfile.read(path)
    if audio.dtype.kind == "i":
        audio = audio / np.iinfo(audio.dtype).max
    detector = PlopDetector(rate, cfg.detection.threshold)
    chunk = rate // 50
    for i in range(0, len(audio), chunk):
        for t, score in detector.feed(audio[i:i + chunk]):
            print(f"{t:7.2f}s  plop (score {score:.2f})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("listen")
    sub.add_parser("run")
    sub.add_parser("replay").add_argument("file")
    args = ap.parse_args()
    cfg = config.load()
    try:
        if args.cmd == "replay":
            replay(args.file, cfg)
        elif sys.platform != "win32":
            sys.exit("listen and run need Windows")
        elif args.cmd == "listen":
            listen(cfg)
        else:
            run(cfg)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

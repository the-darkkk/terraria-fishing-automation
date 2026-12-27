"""The fishing logic: cast, wait for the landing, wait for the bite, reel in."""
import random


class Fisher:
    """Decides when to click. No audio or Windows code here, so it can be tested anywhere."""

    LAND_TIMEOUT = 3.0      # no landing plop: the cast failed, or the click reeled in instead
    SETTLE = 0.7            # ignore plops right after landing (bobber bouncing)
    BITE_TIMEOUT = 90.0
    MAX_FAILS = 10          # casts in a row with no landing
    MAX_DRY = 3             # casts in a row with no bite (out of bait?)

    def __init__(self, log=print):
        self.log = log
        self.catches = 0
        self.reset(0.0)

    def reset(self, now):
        self.fails = self.dry = 0
        self.go("cast", now + 0.5)

    def go(self, state, until):
        self.state, self.until = state, until

    def status(self, now):
        """What the bot is doing right now, in a few words."""
        if self.state == "waiting":
            return f"waiting for a bite, {int(now - self.landed)} s"
        return {"cast": "casting", "landing": "waiting for the bobber to land",
                "reel": "bite!", "reel_empty": "recasting", "stopped": "stopped"}[self.state]

    def step(self, now, plop):
        """Return True when it is time to click. Sets state to 'stopped' on giving up."""
        due = now >= self.until
        if self.state == "cast" and due:
            self.go("landing", now + self.LAND_TIMEOUT)
            return True
        if self.state == "landing":
            if plop:
                self.fails = 0
                self.landed = now
                self.log("bobber in water, waiting for a bite")
                self.go("waiting", now + self.BITE_TIMEOUT)
            elif due:
                self.fails += 1
                self.log("did not hear the bobber land, clicking again")
                self.go("cast", now)
                if self.fails >= self.MAX_FAILS:
                    self.log("stopping: cannot hear the bobber (sound on? aimed at water?)")
                    self.go("stopped", now)
        elif self.state == "waiting":
            if plop and now - self.landed > self.SETTLE:
                self.dry = 0
                self.go("reel", now + random.uniform(0.08, 0.25))
            elif due:
                self.dry += 1
                self.log("no bite for a long time, recasting")
                self.go("reel_empty", now)
        elif self.state in ("reel", "reel_empty") and due:
            if self.state == "reel":
                self.catches += 1
                self.log(f"bite #{self.catches}, reeling in")
            self.go("cast", now + random.uniform(1.2, 1.8))
            if self.dry >= self.MAX_DRY:
                self.log("stopping: no bites at all (out of bait?)")
                self.go("stopped", now)
            return True
        return False

# Terraria fishing bot

Fishes for you in Terraria by listening for the splash. It doesn't read the game's memory or look at the screen.

![Reeling in a catch](images/fishing.png)

## Setup

You need Windows 10 (2004) or newer and Python 3.11 or newer.

```
git clone https://github.com/the-darkkk/terraria-fishing-automation
cd terraria-fishing-automation
pip install -r requirements.txt
```

## Usage

1. Run `python fisher.py run`.
2. In Terraria, hold the rod and aim at the water.
3. Press **F5** to start or pause, **F6** to quit.

A small panel at the top of the screen shows what the bot is doing. Clicks go through it.

![On-screen panel](images/osd.png)

To check that it hears your game, run `python fisher.py listen` and fish by hand. It counts splashes and never clicks.

Tips:

- Keep the game sound on and turn the game's music down, since loud music can hide the splash. Other programs, like Discord, don't matter.
- If the panel is not visible in fullscreen, switch Terraria to borderless.
- If clicks don't register and Terraria runs as administrator, run the bot as administrator too.

## Settings

Everything is in [config.toml](config.toml), with a comment on each setting. Restart the bot after editing. The ones you're most likely to change:

| Setting | Default | Meaning |
|---|---|---|
| `threshold` | `0.85` | How closely a sound must match the splash. Lower it if bites are missed, raise it if the bot reels in for nothing. |
| `start_pause`, `quit` | `F5`, `F6` | Hotkeys. |
| `source` | `"game"` | `"game"` hears only Terraria, `"all"` hears everything on your PC. Try `"all"` if the bot can't hear the game. |

## How it works

Fishing bots often use computer vision to watch the bobber, which can break when the rod, background or lighting changes. This one uses audio.

- **Capture:** it records only Terraria's own sound, through Windows' built-in WASAPI process loopback, so voice chat and music players don't get in the way. There is no virtual cable or extra driver. It can also record everything your default headphones or speakers play, picked up automatically at startup.
- **Detection:** the sound is filtered to 300-3000 Hz and compared with a short sample of the splash, `plop.wav`, using normalized cross-correlation. Volume doesn't matter, only the shape of the sound. The game varies the pitch, so the sample is compared at 33 slightly different pitches.
- **Logic:** the bobber makes the same splash when it lands and when a fish bites. After a cast, the first splash means it landed and the next one means a bite, so the bot reels in and casts again.

## License and credits

The code is under the [MIT license](LICENSE). The license does not cover `plop.wav` or the pictures in `images`, which contain Terraria material.

Terraria, including its graphics and sounds, belongs to [Re-Logic](https://re-logic.com). `plop.wav` is a 0.16-second sample of the game's splash sound, taken from a gameplay recording and used only for detection. The images show the game too. No rights to any of this are claimed or granted here, and it will be removed if Re-Logic asks.

This is an unofficial fan project, not affiliated with or endorsed by Re-Logic.

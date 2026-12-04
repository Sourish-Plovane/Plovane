"""The ad's timeline, shared by the picture (film.py) and the sound (audio/mix.py). Seconds from the first frame.

Music: Rockot, "Corporate Ambient Piano" (107.7 BPM): a soft bed, so it leaves room for a voice.
The track starts on its piano accent at 6.54 s, which lands on the gold flare at 8.35 s (film = track + MUSIC_AT).
Its accents then fall every two bars (4.46 s). Before the end it crossfades into the track's own ending, so that
the outro accent (185.98 s in the file) lands on the gold logo at 77.99 s; the end chord then fades with the card.
"""
MUSIC_FILE = 'music_ambient_piano_rockot.mp3'
MUSIC_IN = 6.54                   # where in the file the music starts (its accent)
MUSIC_AT = 8.35 - MUSIC_IN        # film time of the track's 0 s
OUTRO_HIT = 185.98                # the outro accent in the file; it lands on B['logo']
BEAT = 60 / 107.666               # 0.5573 s
BAR = 4 * BEAT                    # 2.229 s

# opener (white): headlines at 0.5 / 5.0 / 6.5, everything sucked in at 7.6, gold flare + "Meet Plovane." at 8.35
O_SUCK, O_POINT, O_LOGO, O_END = 7.6, 8.25, 8.35, 9.5

B = dict(
    recede=9.5, build=10.5, hold=14.5,
    drew=15.87,                   # "Atlas drew it."                   -> on the hit at 16.47
    first=19.87, first_end=23.26, # "For the first time…"              -> on the hit after the stop, 20.07
    lift=23.26, dive1=25.66,      # blocks lift; dive into Inference
    file=28.06,                   # answer.py opens (a longer, steadier dive into Inference)
    every=28.67, push=30.97,      # "Every file. Every step."          -> hit 29.27
    steps=32.47,                  # step cards pop out                 -> hit 32.47
    words=33.77, out=37.6,        # "In words you can read."           -> hit 34.47; pull out into the big stop
    logic=39.1, logic_h=41.4,     # the card types its rule, Model API turns red; then "It writes the logic, too." (section B)
    ready=43.35,                  # "Ready-made by default."           -> hit 43.55
    globe=46.47, globe_h=47.88,   # the Earth                          -> hit 46.47; headline on 48.08
    back=50.5, snap=52.5,         # back to the board; pieces snap      -> the drop at 52.5
    nums=55.9,                    # helpers -> template (53.5) -> Claude fills the gaps (54.5); 2,097 / 244 / 3 land by 57
    ovl=59.08, views=60.08,       # montage: a view every half bar (60.08, 60.87, 61.66, 62.45)
    ovl_h=63.47,                  # "One board. Every point of view."  -> hit 64.07
    dive2=66.07, cfg=67.57,       # dive into config.py                -> hit 66.07
    flash=67.67,                  # the key flashes red, on eighth notes
    regret=68.97,                 # "It stops what you'd regret."      -> hit 69.27
    pull=72.87, morph=74.47,      # pull out; swirl into light          -> hits 72.87 / 74.48 (light blooms in the stop)
    logo=77.99,                   # the gold logo sets                 -> the final hit
    end=78.99, fin=83.0)
# The moves start slowly (eased), so an event that starts exactly on a hit reads as late. The picture leads the
# music by LEAD: what you see lands on the beat. Instant events (the red key flash) and the logo stay on the hit.
LEAD = 0.15
for _k in list(B):
    if _k not in ('recede', 'build', 'flash', 'logo', 'end', 'fin'): B[_k] = round(B[_k] - LEAD, 3)
VIEW_STEP = 2 * BEAT              # montage: one view per half bar
STROBE = [(0.0, 99)]                                                                  # the key lights red once, smoothly

# Plovane Atlas ad: audio plan (voiceover, music, sound effects)

> **Update:** the edit is now cut to Viacheslav Starostin, "Product Launch" (152 BPM), and the film runs **83 s**.
> The current times live in `timeline.py` (the picture and `audio/mix.py` share it). The tables below are from
> the earlier 86.5 s cut: use them for wording and mood, and take every timestamp from `timeline.py`.
> To add a voiceover: `python audio/mix.py vo.wav` (the music ducks under the voice).

Film length (earlier cut): **86.5 s**. Every cut sat on a 0.5 s grid (120 BPM: one beat = 0.5 s, one bar = 2 s).
All times below are seconds from the very first frame.

---

## 1. Voiceover script

Tone: calm, warm, confident, close to the mic. Unhurried, like explaining something you're proud of to one person, not announcing to a room. Leave the pauses in; the picture does half the talking.

"Start" is when the line should begin. "Must end by" is the next picture beat, so stay under it.

| # | Start | Must end by | Line | On screen at that moment |
|---|---|---|---|---|
| 1 | 0.6 | 2.8 | AI writes code faster than ever. | "AI writes code fast." |
| 2 | 4.9 | 6.4 | But nobody knows what it built… | "Nobody knows what it built." |
| 3 | 6.6 | 7.5 | …until it breaks. | "Until it breaks." (red) |
| — | 7.6 | 8.3 | *(silence: the windows get sucked in)* | |
| 4 | 8.6 | 9.6 | Meet Plovane. | Gold logo, "Meet Plovane." |
| 5 | 10.8 | 14.4 | Atlas reads everything your AI wrote… | Arrows drawing themselves |
| 6 | 14.8 | 15.9 | …and draws it. | Finished board |
| — | 16.0 | 18.4 | *(silence: let "Atlas drew it." land)* | "Atlas drew it." |
| 7 | 19.0 | 23.0 | For the first time, you can see what the AI built. | Headline, line by line |
| 8 | 25.4 | 27.4 | Go into any part of it. | Dive into the system |
| 9 | 28.6 | 30.6 | Every file. Every step. | "Every file. Every step." |
| 10 | 34.0 | 36.4 | All in words you can read. | "In words you can read." |
| 11 | 38.4 | 42.8 | It writes the logic, too. Red means something failed. | Logic card |
| 12 | 43.2 | 45.4 | Ready-made templates first. New only when it's needed. | "Ready-made by default…" |
| 13 | 48.2 | 53.2 | Before your AI writes a line, Atlas finds what already exists. | Globe: open source + Plovane library |
| 14 | 55.6 | 61.3 | Plovane assembles the verified pieces into a template; your agent only fills in the gaps. Two thousand tokens saved. | Helpers rise from the globe, the engine builds a template, Claude fills the gaps, numbers |
| 15a | 62.5 | 63.4 | API. | Wipe to API view (each request passed or failed) |
| 15b | 63.5 | 64.4 | Testing. | Wipe to Testing view |
| 15c | 64.5 | 65.4 | Developer. | Wipe to Developer view |
| 15d | 65.5 | 66.4 | Security. | Wipe to Security view |
| 16 | 66.7 | 68.9 | One board. Every point of view. | Headline |
| 17 | 69.2 | 70.9 | And when your AI leaves a secret in the code… | Dive into config.py |
| — | 71.0 | 72.0 | *(silence: the red key flash)* | |
| 18 | 73.1 | 75.4 | …Atlas stops what you'd regret. | "It stops what you'd regret." |
| — | 75.5 | 81.5 | *(silence: music carries the morph into the logo)* | |
| 19 | 81.8 | 84.2 | Plovane. Know what your AI built. | End card |
| 20 | 84.6 | 86.3 | Join the waitlist. | Button |

About 120 words in total, which is slow and roomy for 86 seconds. Line 14 is the tightest: read it at a natural pace and I'll fit it.

### Recording tips
- **Format:** WAV, 48 kHz, 24-bit, mono. No processing baked in (no compression, EQ or reverb); I'll do that in the mix.
- **Room:** the quietest, deadest room you have (a closet full of clothes is great). Turn off fans and AC.
- **Mic:** 15–20 cm from your mouth, slightly off-axis, with a pop filter. Peaks around −12 dBFS.
- **Takes:** read each numbered line **3 times**, with a 2-second pause between takes. Vary the delivery a little (one plain, one warmer, one slower).
- **Room tone:** record **10 seconds of silence** at the start, without moving.
- **Files:** either one long file with lines in order, or one file per line named `vo_01.wav`, `vo_02.wav` … Both work.
- **Timing:** you don't need to hit the timestamps live; I'll place each line on its mark.

---

## 2. Music

With a voiceover, the music needs to stay out of the way of the voice: **sparse in the middle frequencies, emotional, and building**. Think of an Apple keynote product film: minimal piano or pulsing synth, a slow build, one big resolve.

- **Tempo:** 120 BPM (essential; every cut is on this grid).
- **Length:** at least 87 s. If you can, get separate stems (drums, bass, melody, pads) so I can drop parts under the voice.
- **Mood:** tense, then hopeful, then confident, then a warm landing.
- **Instruments:** felt piano or pluck, soft analog pad, light pulse/percussion, a sub for the big hits. No vocals, no big EDM drops.
- **Licensing:** use royalty-free music you're allowed to use in an ad (Artlist, Musicbed, Epidemic Sound, or similar), or a composer.

| Time | Section | What the music does |
|---|---|---|
| 0.0–7.6 | Opener (chaos) | Tense and busy: ticking, clock-like plucks, rising. |
| 7.6–8.3 | Suck-in | Reverse swell, then **one beat of total silence**. |
| 8.35 | "Meet Plovane." | Main theme starts: warm, wide chord. |
| 10–36 | Board, dives, files | Calm and curious: soft piano and pad, light pulse. Keep it low under the voice. |
| 36–61 | Logic, globe, numbers | Slowly add layers; the momentum builds. |
| 61.5–67 | Montage | The energy peaks: drums in or double-time, on the 4 wipes. |
| 69–75.5 | Security | Strip back to tension (a low drone and a heartbeat pulse). |
| 77.5–80.5 | Liquid morph | A rising swell. |
| 80.5 | Gold logo | **The biggest, warmest chord in the film.** |
| 81.5–86.5 | End card | Hold, then a gentle tail. Silent by 86.5. |

---

## 3. Sound effects

Keep these **subtle**; under the voice they should be felt more than heard. The ones marked ★ are hero moments and can be louder (they fall in gaps in the voiceover).

| # | Time | On screen | Sound |
|---|---|---|---|
| 1 | 0.5–7.5 | Code windows piling up | Layered fast keyboard typing, plus soft window pops |
| 2 | 6.5 | "Until it breaks." | Short error buzz / glitch hit |
| 3 ★ | 7.6 | Windows sucked into a point | Reverse whoosh / implosion |
| 4 ★ | 8.35 | Gold flare | Bright shimmer + deep sub boom |
| 5 | 9.5 | Board appears | Soft air whoosh |
| 6 | 10.5–14.5 | Arrows draw | Light "pen on glass" ticks, very quiet |
| 7 ★ | 16.0 | "Atlas drew it." | Gentle chime |
| 8 | 23.0 | Block lifts | Soft glassy lift |
| 9 | 25.5, 27.5, 31.0 | Dives in | Short zoom whooshes |
| 10 | 32.5 | Steps appear | Soft clicks, one per card |
| 11 | 36.5 | Pull out | Reverse whoosh |
| 12 | 38.0 | Logic card | Tiny code ticks |
| 13 | 45.5 | Globe | Airy sweep |
| 14 | 48.0–53.0 | Dots along arcs | Faint data blips |
| 15 ★ | 55.5 | Pieces snap in | Two clean magnetic snaps |
| 16 | 58.0 | Numbers count up | Fast soft ticking, ending in a small ding |
| 17 ★ | 62.5, 63.5, 64.5, 65.5 | Scan-line wipes | Electric swipe on each wipe |
| 18 | 69.0 | Dive into config.py | Zoom whoosh |
| 19 ★ | 71.0, 71.2, 71.4, 71.8 | Red key flash | Alarm blips; hold the last one |
| 20 | 73.0 | "It stops what you'd regret." | Low soft hit |
| 21 | 75.5 | Pull back | Reverse whoosh |
| 22 ★ | 77.5 | Board turns liquid | Liquid morph swell |
| 23 ★ | 80.5 | Gold logo forms | The same shimmer as #4, to bookend the film |
| 24 | 85.0 | "Join the waitlist" | Soft UI click |

Free and licensable SFX sources: the Artlist/Epidemic SFX libraries, Soundly, Freesound (check each licence), or a Splice pack such as "UI / Interface" and "Cinematic Whooshes".

---

## Delivery
Send me the voiceover WAV(s), the music file (or stems), and any SFX files. I'll sync everything to the picture, duck the music under the voice, mix to −14 LUFS for the web, and render the final video with sound.

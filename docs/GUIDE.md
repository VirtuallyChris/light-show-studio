# Light Show Studio: the full guide

Everything in detail. For what the app is and a quick start, see the [README](../README.md).

Light Show Studio drives Govee smart lights over the local network in real time (and Philips Hue
lights through the Hue Bridge, see **Philips Hue**). **Shows** is a sequencer for building a show on
a saved song beat by beat, and **Party** relays a Spotify Jam and builds a show for every song as it
plays. No cloud, no Govee account, no API key.

The lights are driven in Govee's real-time per-segment mode, the LAN protocol Govee's desktop app
uses for Razer Chroma: every segment (LED zone) of a light is set individually, instantly, many
times a second, with no fade.

(The original microphone light show, `lightshow run`, and its `audio`, `test` and `probe` commands
were retired once the studio did all of it.)

## Where everything is

The app has five places, on the left rail, and the phone has the first of them in your pocket.

| Place | What it holds |
|---|---|
| **Party** | Start and stop, where it plays, the song and its colors, vibe and genre, up next, colors for the night, Moments, Energy, rooms and their volumes, Bulb Studio's switches. Get started shows here until your home is ready. |
| **Shows** | Every song, saved or learned. Click one for the timeline editor. Review goes through what the app learned, and Learn a playlist studies songs ahead of the party. |
| **Home** | The map of your home, beside your lights (name, LED count, direction, Philips Hue), rooms and speakers. |
| **Add-ons** | Bulb Studio, the Reolink doorbell and Home Assistant, each set up on its own card. |
| **Settings** | Spotify, your phone's QR code, AI models and kept song copies, updates, and **Fine tuning**: timing, the delay, sound devices, the silent demo and the log. |

**Light Show Studio on your phone** has three tabs: **Now** (the song, up next, colors), **Moments**, and **Rooms** (Energy, rooms and
volumes, the live view, and Edit rooms). Set up everything else on the computer, which has to be open during a party,
because it drives the lights. Bulb Studio opens on the computer only; on the phone its shows have their switches.

## Setup

1. In the **Govee Home** app open each light -> settings (gear) -> turn on
   **LAN Control**. Lights without it will not answer the scan.
2. Install Python 3.11+ and the dependencies:

   ```bash
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

3. Optional: copy `config.example.json` to `config.json` and put your own
   light's MAC and LED count in it. Without it the studio starts every light at
   10 zones and you set the real count in **Home**, **Lights**, which saves it for
   you. `config.json` holds your network's addresses, so it stays out of git,
   as do the songs you drop in; the show designs saved next to them
   (`shows/<song>/project.json`) are kept.
4. Optional: add-ons (see **Add-ons** below) may need a little more. The doorbell
   needs `.venv\Scripts\python -m pip install -r requirements-addons.txt`.

### Set up your home

1. **Lights.** Open the app: it finds every Govee light with LAN Control on.
   Name each one in **Home**, **Lights**, and set its LED count. Until you tick
   some, every light found plays (`default_light` in `config.json` starts with
   just that one instead).
2. **Rooms.** In **Home**, **Rooms** (or **Edit rooms** on the phone's Rooms tab).
   Add a room for each part of the house and tap the lights and speakers that
   stand in it.
3. **The house map.** It is in **Home**, beside them (on the phone, **Map the
   house** under **Edit rooms**). Tap **Edit floor plan**, then **Add room** and
   tap the plan for each room (named after your rooms, in turn). Drag a room to
   move it, drag a corner to resize it, or type its width and depth in feet. Add
   furniture the same way (an island, a couch) to find your way around. **Rooms
   on the map** leaves a room off it (an office with a test strip, say). Then
   **Done**, and place each light where it stands: pin a strip's first and last
   segments and every corner, put each pole where it stands. A new home opens the
   floor plan by itself.

Everything about your home stays in `config.json` and `shows/` on your computer,
never in git: the lights and their addresses, the rooms, the map, the speakers'
measured delays, your Spotify sign-in, the add-ons' settings. Other settings you
may set there: `party_opener` (a saved show the party opens with when it is not
learning ahead) and `party_hidden_output` (see **The party**).

The studio takes changes only from its own pages, so another website open in a
browser at home cannot stop the party or drive the lights. If you open it under a
name of your own (through a proxy, say), list that name in `config.json`:
`"allowed_hosts": ["lights.example.com"]`.

### Philips Hue

Hue lights play alongside the Govee lights, streamed in real time through the
Hue Bridge (the Hue Entertainment API, the one the Hue Sync apps use).

1. **Set up an Entertainment area** in the Hue app (Settings, Entertainment
   areas) with the lights you want in shows. Each light in it is one light in
   the studio, named as in the Hue app; a gradient strip's zones are its
   segments. Lights in no area are listed grayed out, with a hint to add them.
   A bridge with no Entertainment area at all still plays every light, but
   slowly (about ten changes a second for the whole bridge), so set one up.
2. **Pair once.** The studio finds the bridge on the network by itself and lists
   it in **Home**, **Lights**. Press **Connect**, then the round button on top of
   the bridge, with nothing playing: within half a minute it pairs, and its lights
   appear. The studio keeps the bridge's key in `config.json` under `hue`; you
   never pair again.
3. Tick the Hue lights like any other. When a show lets them go, the Hue app's
   own colors come back.

With several Entertainment areas the studio plays the one with the most lights;
put `"area": "<its id>"` under the bridge in `config.json` to choose another
(`/api/hue` lists them). `"hue": {"scan": false}` turns the Hue side off.

Not yet tried on real Hue hardware: written against the Hue API documentation
and tested against a fake bridge, with the encrypted stream checked against
mbedTLS (the library the bridge runs).

### Add-ons

Features for one kind of home are add-ons, off until you add them in **Add-ons**.
While one is off it does nothing in the background.

- **Doorbell.** A Reolink video doorbell plays a moment (see **The doorbell plays
  a moment**). Needs `requirements-addons.txt`.
- **Bulb Studio.** An app of its own (`bulbstudio/`: looping shows on Govee bulbs
  over Govee's cloud, with a sound on a speaker). Its card opens it, on the computer
  only; its shows switch on and off on **Party** and the phone's Rooms tab. It needs
  your own Govee API key; see `bulbstudio/README.md`.
- **Home Assistant.** Tells Home Assistant through a webhook when the show starts
  or stops playing on the lights, and which ones, so its own brightness
  automations can stand aside meanwhile. `GET /api/homeassistant/state` gives the
  same for a RESTful sensor. A test copy never tells Home Assistant anything.

**Naming lights.** Click a light's name in **Home**, **Lights** (it shows the model,
like H608D, until named) and type. The name is used in the preview and in each
clip's light picker. Names you gave the lights in the Govee app cannot be read:
Govee keeps them in its cloud, and on the network the lights announce no name of
any kind (no hostname, NetBIOS or mDNS). Names are saved in `config.json` against
the light's MAC and its own device id, so a new IP address does not lose them.

`lightshow.cmd` in this folder runs the tool with the venv, so the commands
below can be typed as `lightshow ...` from this directory (`.\lightshow ...` in PowerShell).
**Double-click `Light Show Studio.vbs`** to open the studio like an app: one
window appears and nothing else. The server runs invisibly behind it, with no
console window or taskbar entry, and shuts itself down a few seconds after you
close the studio window. Its messages go to `studio.log` in this folder, each with its
date and time and on disk at once, so they are there however the studio ended (the next
start says so if it never closed properly). Each party is also kept second by second in
`logs/party-<date>.csv`, the last 30 of them: where Spotify, the room and the speakers were. A
second double-click while it is running just opens another window on the same
studio. `studio.cmd` is the same thing from a terminal, with the output visible.

For a desktop icon, make a shortcut to the `.vbs` (right-click it, *Send to*,
*Desktop*) and give it `Light Show Studio.ico`. The same icon is the page's
favicon and web-app manifest icon, which is what the app window shows in its
title bar and on the taskbar; `tools/make_icon.py` redraws every size.

The studio opens in a **borderless app window** (Chrome, Edge or Brave, whichever
is installed) with no tabs or address bar, using its own browser profile so it
keeps its size and stays out of your normal browsing. Closing that window quits
the studio, the way a desktop app would. Use `--tab` for an ordinary browser tab,
`--stay` to leave the server running after the window is closed, and
`--no-browser` to open nothing.

## Usage

```bash
lightshow studio                        # open the studio (what the desktop shortcut runs)
lightshow devices                       # scan the LAN, show IP / wifi MAC / SKU / segment count
lightshow calibrate Everywhere          # measure the Cast delay of a speaker or group with the mic
```

## Shows: build a show on a saved song

**Shows** lists every song, saved or learned. Click one for a full sequencer: it
finds the tempo, beat grid, sections and drops, and you arrange tempo-synced
effects on layered lanes over the waveform.

To add one, drag an audio file onto the page (MP3, WAV, FLAC, OGG, M4A) or press
**Add a song**. First analysis of a song takes 10-20 seconds; it is cached after
that. Saved shows live in the `shows/` folder.

**Workflow**

1. **Pick lights** in **Home**, **Lights**. The studio finds them by itself: when it
   opens, every half minute while nothing is playing, and when its window
   comes back to the front. The strip you started with is ticked by
   default; tick others to include them. Set each light's segment count here.
   If a light is mounted the other way round (a left-to-right comet runs right
   to left on it), press its **⇄** button: everything sent to that light is
   mirrored, the preview stays as designed, and the setting is remembered.
   **Around the room:** drag the lights by their grip (⋮⋮) into the order they
   stand around the room, once. The ticked lights, in that order, are the room:
   the first half one side, the rest the other. With two or more ticked, every
   auto-built show (the party included) uses the room with no extra work: drops
   split it in two colors that swap on the beat (**Room split**), buildups run a
   light around it lamp by lamp (**Room chase**), and some verses roll a swell
   around it (**Room wave**). They are also in the library under *Around the
   room*. With one light they play across that light's own strip.
2. **Auto-build show** generates a complete show from the detected structure
   as a starting point: aurora in intros, gradients and beat pulses in verses,
   hits all around the room through buildups, a white blast and rainbow on drops,
   and fades on the outro, with the palette changing per section.
   **How hard it goes depends on the kind of music.** Each song gets a show
   style:

   | Style | Typical music | What the lights do |
   |---|---|---|
   | Chill | ambient, jazz, folk, soul, classical | Slow fades and drifting light. No strobes, no flashes |
   | Groove | rock, pop, hip hop, indie, R&B | Moves on the beat. Drops lift without flashing; buildups strobe to 1/8 notes |
   | Dance | house, trance, EDM, metal | Drops flash every other beat, softer, in the song's own colors; buildups strobe to 1/16 notes |
   | Rave | dubstep, drum and bass, techno | Everything: 1/32 strobes, blasts, rushes on drum fills, rainbow drops |

   The accents on top (one-shots on the biggest lead moments, the lead traced, ghost-note
   sparks) follow the style too: none in a chill song, two one-shots a drop in groove,
   three in dance, all of them in rave.

   The genre comes from a model that listens to the song: MAEST (MTG, trained on
   the 519 styles Discogs gives music, about 350 MB, downloaded once, runs in the
   model environment described below; non-commercial licence). It hears styles,
   not just "rock" or "electronic": Pop Rock, Pop Punk, Indie Pop, Synth-pop,
   Dance-pop, Electro House, Dubstep. It replaced MIT's Audio Spectrogram
   Transformer (AudioSet), which put pop and rock songs under dance music
   (Hastings' *Take Mine* as dubstep, Madeon as drum and bass); on 60 songs with a
   known style MAEST gave the right style to 52, AST to 49, and AST's misses were
   mostly too hard. AST is still the fallback where MAEST cannot load, and songs
   whose genre was heard by AST are heard again when opened. Discogs has no
   future bass or melodic dubstep, so those can come out a style softer. In
   the party the genres Spotify lists for the artist count too. The model's
   middle guess counts, not an average (a faint "dubstep" among pop guesses does
   not drag a pop song up a style), and when its guesses are unsure the song leans
   to Groove. The song's own energy moves it only a little, measured from how
   loud a modern master normally is, so a loud rock song is still rock. (At a
   party in October 2026 three songs in four came out Dance or Rave, indie bands
   included; with this rule the same 34 songs came out 24 Groove, 7 Dance, 2 Rave,
   1 Chill. Songs learned before the change are styled again from what was heard.) The Song
   panel (nothing selected) shows what the model heard and lets you choose the
   style yourself; press **Auto-build show** again to rebuild in it.

   **Shows keep up with the studio.** How shows are built is versioned, and every
   saved show records the version it was built with and the analysis it was built
   on. A show built by older logic is rebuilt when it is opened, keeping its
   settings (style, main color): in the studio it is then saved, the old one kept
   as `project.before-rebuild.json`; at a party or as a moment it is rebuilt as it
   plays. A show changed by hand since it was built is never rebuilt by itself:
   opening it says it is out of date, and **Auto-build show** rebuilds it. (A test
   copy of the studio, `--no-lights`, never saves or deletes a show.) The effects a
   show is made of are drawn for each song from its vibe and genre, never chosen
   by hand.
3. **Tweak**: drag effects from the library onto any layer, drag clip edges
   to resize, drag the body to move, Alt-drag to copy. Layers are numbered
   from the bottom; higher layers sit on top, so a comet on layer 2 rides over
   a gradient on layer 1. Add as many layers as you like with the **+ add
   layer** strip, right-click a layer name to insert, remove or reorder, and
   click its eye to hide or show it.
   Clips never overlap inside a layer: dropping one where another already is
   places it on the next free layer up, resizing stops at the neighbour, and a
   drag into an occupied spot slides to the nearest gap. Each clip has its own
   parameters, opacity, blend mode and fades in the inspector.
   **Which lights play is not part of a show.** Tick them in **Home**, **Lights**,
   and every song, the preview and the party use that one selection; opening a
   song never changes it. It is saved in `config.json` by each light's MAC.
   **Selecting several at once** works as in a DAW: drag across empty space
   to box-select, <kbd>Shift</kbd>+click to add or remove one,
   <kbd>Ctrl</kbd>+<kbd>A</kbd> for everything. Drag any selected clip and
   the whole block moves together, keeping its shape across layers; if the
   block would land on something outside it, it stays put.
   <kbd>Ctrl</kbd>+<kbd>C</kbd>/<kbd>X</kbd>/<kbd>V</kbd> copy, cut and paste
   the block at the playhead, <kbd>Ctrl</kbd>+<kbd>D</kbd> duplicates it right
   after itself, <kbd>Delete</kbd> removes it, and right-clicking gives the
   same menu, with *Paste here* landing the block where you clicked. The
   inspector shows the group with one opacity slider and one color choice
   for all of them.
4. **Colors**: no effect owns a color; every clip does. Effects that used to
   be named for one (White flash, Rainbow, Rainbow chaos) are now Flash, a
   Gradient sweep with the Rainbow preset, and Chaos, and they simply start
   out white or rainbow until you change them. Pick **Single color** in the
   inspector when one color says it best, which is often. Every clip carries
   its own colors, shown as a color bar
   along the bottom of the clip on the timeline. Select a clip and pick from
   the visual palette grid in the inspector, choose *Custom* for your own
   color swatches. Clips without their own choice use the song's
   **Default palette** (in the Song panel of the inspector). Dropping an *effect* onto an
   existing clip swaps the effect and keeps the clip's timing, layer, colors
   and opacity. Click the eye on a layer name to hide that layer while you
   work on the others.
5. **Play** with **On the lights** on (above the timeline) to
   drive the real lights in sync with a live preview of every strip. **Lights' timing** (Settings, Fine tuning)
   sends the lights a few milliseconds ahead of the audio to line them up by
   eye; it is saved once for every song.
   The switch is on when the studio opens (unless you last switched it
   off), but the lights keep showing whatever they were until something plays:
   then the studio remembers each light's power, brightness and color and takes
   it over at full brightness. Closing the studio (or switching **On the lights** off)
   gives every light back as it was, and so does unticking one light in **Home**,
   **Lights**, just that light; ticking one mid-show takes it over the same way. A
   scene from the Govee app comes back by itself; the network control can only
   restore power, brightness and a single color.

**Casting to Google speakers.** Pick a Cast speaker or speaker group under
**Plays on** (groups are marked) and press **Cast**. The studio serves the
song to the speakers over the LAN and follows *their* playback position, so
the lights stay in sync with what you hear around the house. Play, pause,
seek and stop work as usual. **PC audio** keeps playing the song on this
computer too, delayed by the same **Cast offset** as the lights: turn the
offset until the room and the house sound together, and the lights are in
sync as well. The slider next to it is the speakers' volume. **Stop cast**
returns playback to the PC.

**The offset measures itself.** A few seconds after you start casting, the
studio listens to the room through the microphone, lines up what it hears
against the song's own audio, and fills in the offset. It mutes **PC audio**
for those few seconds so it hears only the speakers, then puts it back. The
answer is saved per speaker in `config.json` and reused the next time you cast
there, with a quick re-check on each new session. Press **Sync check** to
measure again at any time, and type your own number to override it for a
project. A speaker usually measures about 300 ms.

Behind that: a Cast speaker asked to start at, say, 95 seconds has to guess
which byte of the file that is. In a variable bitrate MP3 the guess is wrong
by up to a second and a half, and it stays wrong for the rest of playback, so
every start position drifted by a different amount. The studio now hands the
speaker a stream that already begins at the requested second, so the speaker
never seeks. What remains is that speaker's own fixed output delay, which one
measurement pins down for the whole session. Measured on one speaker before
the change, starting at four different points gave offsets spanning 1143 ms;
after it, 47 ms, which is the measurement's own resolution.

Seeking and pausing keep that figure. A seek loads a fresh stream at the exact
new second, and if the speaker drops a long-paused session, the next play
reloads it where you left off. The old chirp-based `lightshow calibrate
<speaker>` command still exists, but the studio no longer needs it.

**Tempo and bar lines**: the analysis halves the tempo by itself when the grid
counts double: the in-between beats have neither a kick nor a snare. A kick on
1 and 3 with a snare on 2 and 4 is an ordinary backbeat and is left alone. If it
still gets it wrong, open the **Beat grid ▾** menu above the timeline and press
**Halve ÷2**; **Double ×2** doubles it.
Clips keep their place in the song, so nothing moves, but a "1 beat" effect
now means the new, longer beat. If the bar lines sit in the wrong place, press
**Bar−1** or **Bar+1** to shift the downbeat a beat at a time, or right-click
the waveform on a downbeat and choose *Set downbeat to nearest beat*. Sections
snap to bar lines, so getting this right first saves nudging every boundary.

**Beats**: turn on **Beat edit** to fix the grid. Click the waveform to add a
beat, tap <kbd>Space</kbd> along with the music while it plays to lay beats
down, drag a beat to move it, <kbd>Delete</kbd> to remove one. Or set the
**BPM** and press **Regrid from BPM** in the Beat grid menu
for a fresh even grid, and nudge the whole grid with the 10 ms buttons there.
**Bar +1** moves the downbeat.

### AI models

**Section timing by SongFormer (optional, recommended).** Two detectors
work together. The loudness detector (below) decides *what* each part is:
drop, buildup, breakdown. The SongFormer model (ASLP Lab, 2025) decides
exactly *when* each buildup and drop starts: each of those boundaries moves to
SongFormer's nearest one if it is within a few seconds, then onto the bar line.
Quiet transitions keep the loudness detector's timing, which is exact there.
SongFormer alone thinks in pop terms (verse, chorus) and labels dance music
poorly; the loudness detector alone tends to call a drop a bar or two early
when the pre-chorus is already loud. Together, on two songs corrected by hand,
they matched 89-99% of the labels and put 14 of 15 buildup, drop and breakdown
starts within half a second of the hand-placed ones. It takes a few seconds per
song on an RTX-class GPU, and the party uses it too, on audio in memory. The Song
panel says "timed by SongFormer" when it ran, and says why when it could not. A song
analyzed while SongFormer could not run is tried again the next time it is
opened, and **Re-detect** asks again too. To set it up (about 5 GB, once):

```bash
winget install --id Python.Python.3.12 --scope user
%LOCALAPPDATA%\Programs\Python\Python312\python.exe -m venv .venv-songformer
.venv-songformer\Scripts\python.exe -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu126
.venv-songformer\Scripts\python.exe -m pip install "transformers==4.51.1" huggingface_hub librosa soundfile scipy numpy ema-pytorch loguru muq omegaconf tqdm x-transformers einops nnAudio
.venv-songformer\Scripts\python.exe -m pip install demucs
.venv-songformer\Scripts\python.exe -m pip install beat_this
.venv-songformer\Scripts\python.exe -m pip install git+https://github.com/xavriley/ADTOF-pytorch@85c192e78f716ea0b111cc8a5ee4a8f6a3a4f8a9
```

All five models (SongFormer, the stems, the genre model, Beat This, ADTOF) run in **one model
process** (`models_host.py`), started by the studio with the model environment's own
interpreter (no launcher, no console window) and shared with the learn-ahead process, so
each model loads once for the whole app (about 5 GB of memory, 10 s to load them all).
It exits when the studio does, and closing the studio stops it at once. With learn ahead
on, every model loads (and warms up) the moment the studio opens: a "Loading models…" card
shows each one's progress and closes itself once all are ready.

The weights download automatically on first use. The environment lives in the
project folder (`.venv-songformer`, not in git), the folder the studio runs from, and
nowhere else; on the local disk on purpose: a network share is far too slow for
PyTorch. (Do not put it under AppData\Local from a terminal inside a packaged app such
as the Claude desktop app's: Windows quietly keeps what such an app writes there in the
app's own storage, and the studio started from its shortcut never sees it. That is how
the studio once went days with no genre, stems or sections.)
A model that will not start is tried again every 2 minutes, and why goes to
`studio.log` and `models.log`.
Without it, the built-in detector below is used.

**AI models on any machine.** The steps above are for an NVIDIA card on Windows. The
studio also installs the model environment by itself the first time it opens
(`lightshow/studio/model_setup.py`; **AI models and song learning** in Settings shows how
far along it is and can install again): it downloads a standalone Python 3.12
(python-build-standalone, checksum-verified) into `models-env/` in the project folder
(the app's data folder in a packaged app), then pip-installs the requirements file for
the machine:

| Machine | File | PyTorch |
|---|---|---|
| NVIDIA card (Windows, Linux) | `requirements-models-cuda.txt` | CUDA 12.6 |
| AMD card on Linux | `requirements-models-rocm.txt` | ROCm 7.2 |
| AMD or Intel Arc card on Windows | `requirements-models-directml.txt` | 2.4.1 + torch-directml (best effort) |
| Mac with Apple Silicon | `requirements-models-mps.txt` | PyPI (Metal) |
| Anything else | `requirements-models-cpu.txt` | CPU (slower) |

Each brings PyTorch and includes `requirements-models-common.txt`. `LSS_MODELS_VARIANT`
picks a file by hand. Intel Macs and Windows on ARM get no models (no PyTorch builds).
A hand-made `.venv-songformer` is still found first. Every model runs on the best device
(`lightshow/studio/devices.py`): CUDA (ROCm reports as CUDA too), then Apple's MPS, then
DirectML, then the CPU. A model known not to run on DirectML (its spectrogram needs
complex numbers) stays on the CPU, and on Apple, DirectML or AMD a model whose load or
warm-up fails there moves to the CPU for the rest of the run. Whisper runs on an NVIDIA
card or else on the CPU (int8), and the section labeler's XGBoost uses the card only
when it was built with CUDA and an NVIDIA card is present. `LSS_MODELS_DEVICE=cpu` puts
every model on the CPU. Only the NVIDIA path has run on real hardware so far.

**Lyrics, word by word (data only for now).** `lyrics.py` gives a song its lyrics with
the time each word is sung, for light moments on color words, big words and the hook
line later. The words come from LRCLIB (lrclib.net, free and open; most songs synced
line by line), moved onto the copy's own timeline by matching them to what Whisper
(faster-whisper large-v3-turbo) hears in the Demucs vocal stem, and each line is then
forced onto the vocals by a CTC aligner (wav2vec2 MMS_FA, torchaudio) for every word's
start and end. A song LRCLIB does not have keeps Whisper's own words. Learning ahead does it
for every queued song right after learning it, while the copy is still on disk, and writes
`shows\_party\lyrics\<track id>.json` (about 8 s a song; the model loads the first time it is
needed, about 3 GB of the card). It never holds up the song playing now, and a song whose
lyrics fail is learned all the same. `tools\lyrics_backfill.py` does the same for copies
already kept (`party_keep_youtube_copies`), waiting while a party streams. It needs one more
package in the model environment:

```bash
.venv-songformer\Scripts\python.exe -m pip install faster-whisper
```

**How sections are found.** The analyzer works per bar over the whole file,
with signals checked against hand-labelled tracks. A *drop* is loud **and**
full-spectrum: a verse can be just as loud on a modern master, but its mids
are sparse, while a drop's mids and highs light up together. A *breakdown*
loses the sub bass and the level. A *buildup* is the 4-16 bars running into a
drop, bounded by the nearest texture change and extended back while the
brightness and level keep climbing. Everything else with a groove is a
*verse*; quiet first and last stretches are intro and outro. On a
hand-labelled Porter Robinson track it agrees with the human labels 95% of
the time and lands every drop within a second. Press **Re-detect** (in the
**Beat grid** menu) to refresh
sections, drops and the beat grid from analysis without touching your clips,
then fix anything it got wrong by dragging section edges.

**Sections and drops**: drag a section's left edge to move the boundary,
double-click a section to change its type, right-click to split or merge. Drop
markers (red) can be dragged, added and deleted; auto-build puts a blast on
each one. A marker sitting on a section edge moves with it when you drag the
edge, so a drop and its blast stay together.

**Any window size**: the whole studio scales with the window, from a laptop to
a 1440p monitor, text, buttons and timeline alike. The top bar holds the song,
transport, Auto-build and Cast controls; the timeline's own controls (BPM, the
Beat grid menu, snap, zoom, undo, Beat edit, On the lights) sit in a strip right
above it. Below about 1150 px wide the library of effects
becomes a drawer behind the ☰ button, and on a very narrow window the
inspector moves to the bottom. The **?** button lists the keyboard shortcuts.

**Getting around**: the strip across the top is an overview of the whole song
(section colors, a summary waveform and the drop markers). The bright box on
it is what you are looking at: drag it to scroll, drag its edges to zoom, or
click anywhere to jump there. In the timeline the wheel scrolls the layers
when they do not all fit, <kbd>Ctrl</kbd>+wheel (or the wheel over the waveform)
zooms around the pointer, and <kbd>Shift</kbd>+wheel pans. <kbd>Space</kbd> plays and pauses, clicking the waveform seeks,
dragging the ruler scrubs (the playhead snaps to the **Snap** setting, like
clips; hold <kbd>Alt</kbd> to place it freely), and <kbd>+</kbd>/<kbd>-</kbd>/<kbd>Fit</kbd> zoom
from the keyboard. Zooming out can go past the end of the song (up to four
songs' width); the time after the end is shaded, and **Fit** brings the whole
song back to the full width.
<kbd>Ctrl</kbd>+<kbd>Z</kbd>/<kbd>Y</kbd> undo/redo. There is no Save button: everything
saves by itself a moment after each change, and anything still waiting is saved
when the window closes. <kbd>Ctrl</kbd>+<kbd>S</kbd> saves at once and says so.

There are around 40 effects grouped as slow (aurora, gradient, breathe, wave,
twinkle, embers), groove (pulse, chase, comets, dual comets, meteors, pulsar,
orbit, color battle, spectrum, scanner, ripples, sparkles), fast
(strobe, blackout strobe, hyper chase, lightning, chaos, glitch,
halves), the room's buildup (Build-up hits) and one-shot accents (drop
blast, fades, flash, slam, sweep out). Effect timing is always in beats, so a "1 beat" pulse stays locked to
the song whatever its tempo.

**Signature flair: what makes each song sound like itself.** The analysis also
listens for the parts a track is built on, and auto-build gives each one its
own layer, only where the song actually has it:

| Effect | Fires on |
|---|---|
| **Hook strike** | every return of the song's main riff, found by comparing every bar against every other and keeping the motif with the most twins |
| **Lead trace** | notes of the wide lead instrument: a saw synth, horn line or riff. Color and position follow the note played |
| **Lead glow** | lit only while that lead instrument is actually sounding |
| **Ghost sparks** | drum hits landing *between* the beats: fills, ghost notes, shakers |
| **Fill rush** | drum fills and breaks only, speeding up as the fill builds |
| **Bass note** | color follows the bass note, swelling on each new one |
| **Bass hits** | the whole strip flashes on every hit of the bass line, on the beat grid, from the separated bass track |

The lead is taken from the separated "other" track (synths, guitars, keys,
with no drums and no vocals) when the model environment is installed, which is
where a lead synth or a guitar line actually is. Without it, the lead comes from
the stereo side channel (left minus right), which cancels anything panned dead
center, so lead vocals and kick largely drop out and the wide instruments
remain. Either way it follows the synth rather than the singer.

**Energy ramps with the song.** Intros, breakdowns and outros get slow fades
and drifting comets and never flash. Buildups may strobe, because that is what
a buildup is for. A drop only flashes on the beat when the track is genuinely
hard-driving, judged from its own measured drive; a gentler song gets motion
instead: scrolling gradients, crossing comets, orbits.

**Flair punctuates, it does not blanket.** A drop keeps one base effect for its
whole length, and the song's own moments are fired on top as one-shots: a
strike each time the riff returns, a rush through each drum fill, and a
sweep, slam or ripple on the biggest lead hits, spaced at least two
bars apart so a long drop keeps surprising. Quiet sections get none of this.

**Color** comes from the song, not from a fixed table. The key, brightness and
drive pick a small family of palettes that suit the track, and each section
gets its own rotation of one of them, so the show stays coherent without every
drop looking like the last one.

The design rule is *dark space*: a strip that is mostly dark with a few
bright things moving over it feels far more alive than a wall of color, so
the groove effects default to black between their bright parts, the sparse
effects (meteors, pulsar, orbit, dual comets) draw on transparent black, and
auto-build pairs a dim base with one sparse overlay. Auto-build keeps one base
effect and one overlay for the whole of every drop; only the blast on its
first beats is extra. A buildup is **Build-up hits**: every snare (or every
hit, or a beat-by-beat build) lights random stretches all around the room,
never the same ones twice running, and more of them at once as it goes (one at
the start, up to four at the end), brighter and snappier, so the energy builds
around the room rather than along one strip. (The old strip-filling Riser is
gone: a show that had one gets Build-up hits over the same stretch, on the
same drums, when it is opened.) **Strobe riser** is a blackout strobe for the
layer above that steps up into the drop, if you want one.

## The lights' frame rate follows the Wi-Fi

Real-time frames to the lights are one-way UDP: a light never says whether a
frame arrived. But the Wi-Fi they share shows its state in a ping, slow or lost
exactly when frames arrive late and the lights stutter. So while a show plays,
the studio pings the lights it drives (a small ping every quarter second, in
turn, through Windows' own ICMP API), and **each light has a frame rate of its
own**, set from its own replies, between 15 and 60 frames a second: a step down
at once when a ping is lost or the replies turn slow (90th percentile over
90 ms; two steps when a third are lost or they pass 200 ms), and a step back up
after 15 s of clean, quick replies (none lost, under 45 ms), never sooner than
30 s after a step down. Steps: 15, 20, 24, 30, 40, 50, 60; each starts at 24.
Frames go to each light at its own rate, so a light at the edge of the Wi-Fi
never holds back one next to the router. Changes go to studio.log, light by
light. Set `"light_fps_ceiling"` in config.json for a lower top rate (60 if not
set), or `"light_fps_auto": false` to keep a fixed `light_max_fps` for all.

Stress test, casting to Everywhere (the whole house) with all five lights:
3 minutes of a saved show, then 3 minutes of the party's live stream. The two
7-segment poles answered pings slowly (41-60 ms on average, up to 160 ms) and
stayed at 15 frames a second; the three strips (7-11 ms) ran at 40-54. No
errors, and frames never more than 0.18 s apart. One thing seen: while taking
30 frames a second or more, the strips skip about a quarter of status questions
(at 15 every one was answered); whether they also drop frames then cannot be
seen from here.

## Learn a playlist: songs learned ahead of time

A party learns each song the first time it plays (about a minute and a half
ahead of the room, which stays the default for every party), and a learned song
gets its full show from the first beat the next time. Spotify's audio only
plays in real time, so songs cannot be learned any faster than they play; but
they can be learned before the party. In **Shows**, **Learn a playlist**, paste a
Spotify playlist link and press **Learn this playlist** (or **Learn the queue**):
the studio's own hidden Spotify player plays every song of it that is not learned
yet (songs you made shows for are skipped), into the output nobody hears, through
a silent party (no speaker or light is touched). Each song is learned as it ends,
exactly as at a party, and only what is learned is kept, never the audio. The sheet
shows how many are learned and how long is left; when all are learned, Spotify
pauses. It takes as long as the songs do, so a three-hour playlist is something to
start the night before. One Spotify account plays one thing at a time: if Spotify
starts playing anywhere else (a phone taking over) or a party is started, it steps
aside. Reading playlists needs one more Spotify permission: sign in to Spotify again
once in **Settings**.

## Light Show Studio on your phone

The studio also serves itself to phones on the home network. In **Settings**, **Your
phone**, scan the code with the camera or open `http://<this computer's address>:8765/party`,
then choose **Share, Add to Home Screen** on an iPhone (on Android, the menu, **Add to
Home screen**): it opens full screen like an app. It answers only devices on the home
network (private addresses) and this computer. It has three tabs, and the **Party**
screen on the computer has all of the same.

**Now** shows the song the room is hearing (with previous, play/pause and next, which steer
Spotify the way the phone's own controls would: the room hears a skip within the few
seconds it is behind, and a song gone back to was heard or learned ahead already, so it
gets its full show), what comes next, and each song's two colors.

Tap a color to change a song's pair ahead of time from sixteen solid colors (it is kept
for that track; ↺ goes back to the party's). **Just these two colors** in the same sheet
keeps a song to its own two and nothing else: no accents in other colors and no rainbow
drops (a red and orange song stays red and orange); such a song shows a small *2*. A tap
anywhere on a song brings up its colors on one sheet, with its **Vibe**: *Auto* (the style
its analysis found, shown beside it) or Chill, Groove, Dance or Rave picked by hand, for a
song the analysis gets wrong (a chill song taken for a rager). Its **Genre** is there too:
*Auto* (what the analysis heard) or one picked by hand (Pop, Hip hop, Trap, EDM, House,
Dubstep, Drum & bass, Rock, Indie, Metal, R&B, Country, Folk, Jazz, Ambient). The genre
turns on the effects that belong to it (808s and hat rolls for hip hop and trap, wobbles
and glitches for bass music, candlelight for folk) and, with the vibe on Auto, sets the
vibe too (Dubstep is Rave, Folk is Chill). **Your colors / Album art** at the top of the
sheet does what the song's little color chip does: that song alone, in the night's colors
or its album cover's, kept for the track. Vibe and genre are kept for that track
(`shows/_party/styles.json`, `shows/_party/genres.json`), and the song playing is rebuilt in
them at once.

**Colors tonight** sets the colors for every song: **Album art** (each song in its album
cover's two colors), **Your colors**, or **No limits** (every section its own palette).
With **Your colors**, **Edit colors** offers **Two colors** (every song in them) or **A pair
each song**, each color tappable into the sixteen, pairs added or removed; and kept as named
sets (**Save as…**, a Halloween set, a Christmas one) to switch between. A set changed since
it was chosen says so, and **Save** keeps the change in it. Sets are kept in config.json
(`color_sets`). A change of colors reaches the song playing within a second: the studio
rebuilds its show in them.

**Moments** has the big buttons the party stops for (see **Moments** below).

**Rooms** starts with **Energy**, which sets how hard every show goes, live: at 100% the
full show; lower, the song's main color is laid over the show, that much more opaque (at
10%, 90% of the light is the song's color), so the room calms down into one color without
going dark. It is remembered. Below it are the rooms (below), each with one slider, which
moves all its speakers together and keeps their mix (the room is as loud as its loudest
speaker), and **Edit mix** under it for each speaker's own; speakers in no room are listed
after. **Edit rooms** and the live view of the lights are here too.

## Moments: the doorbell, shot o'clock

**Moments** (on **Party**, and the phone's Moments tab) are big buttons for the moments the
party stops for. Press **Edit** beside them on **Party** to make them. There are two kinds.

**Hold a color** puts every light in one color at full brightness, with the music turned down
or paused. Each has a name, a color, the music's level or a pause, how fast the lights fade,
and whether to ask before turning on.

**Play a show**: tap one and the music fades out, Spotify pauses (at a party the room pauses
with it and keeps its buffer), one of your saved shows plays, then Spotify resumes and the
music fades back in where it left off. Tap the running moment to end its show early. Each has
a name and its shows (any saved show; with more than one, one is picked at random each time).
Doorbell and Shot o'clock are there to start with (the doorbell cuts straight to its show,
then fades the music back in); **+ Add a moment** adds more. They are kept in config.json
(`show_moments`), with whether the music fades out and back in, and over how many seconds (up to 30).

**At a party, the show's song plays inside the party's own stream.** The speakers get
one fresh stream, the way a skip jumps at once, that crossfades from the room's
music into the show's song (over the fade-out time; with it off, a straight cut,
as the doorbell does) and, as the song ends, crossfades back into the music where
the room left off (over the fade-in time). The two overlap instead of one stopping
before the other starts, and the speakers are never paused and never load the
show's song in between, so nothing waits. Spotify is paused while the song plays
(the buffer is held) and resumes as the crossfade back begins. Ending a moment early
brings the music back at once, fading in. Each moment's song is decoded ahead of time
(when the studio starts and when moments are saved) and kept in memory; one that is
not ready yet, or longer than ten minutes, plays the way it does without a party.

The fades are made in the audio itself, never on the speakers' volume: a Google
speaker chimes at every volume change, so a fade on the volume was a string of
beeps.

Where the show plays otherwise:

- **No party, the studio is casting**: the room stops at once, the show's song goes
  to the speaker or group, and the studio page plays its lights following that
  speaker's position (less its measured delay). Then Spotify resumes.
- **No party, nothing casting**: the studio page plays the song on this PC with its
  lights.
- **A silent preview party**: the lights only.

Without a party there is no audio of ours to fade, so the music just stops and
starts, and Spotify is paused only if something is playing, and resumed only if
it was. Each moment's show is analyzed ahead of time, and the studio page keeps every
moment's show loaded and asks for the running moment five times a second, so its lights
start with its song; when the moment is over, the party's show is taken up again as it
was, not loaded again. A test copy of the studio (`--no-lights`) only ever
rehearses: every step on its real timing, marked *rehearsal* on the phone,
with nothing touched. Moments have not yet been tried on the real speakers.

## The doorbell plays a moment

A Reolink doorbell can play a moment by itself (the **Doorbell** add-on): on its card in
**Add-ons**, enter its address on the home network, its username and password
(the ones its Reolink app uses) and which moment it plays (**When it rings, play**;
Doorbell to start). The studio logs in to the doorbell and listens to its own event
push over the home network (reolink_aio, the library Home Assistant's Reolink
integration uses; nothing goes through the cloud). A press runs the moment exactly
as tapping it would; a second press within 10 s is the same visitor, and a press
while a moment is running is noted, not run. The connection is checked every minute
and made again if the doorbell drops off the Wi-Fi; the card shows whether it is
listening, when it last rang, or why it cannot reach it. The settings are kept
in config.json (`doorbell`), the password included (it is never sent back to a
page). Change the address and the password is asked for again: it is only ever
sent to the doorbell it was typed for. A test copy of the studio (`--no-lights`) never connects to the doorbell.

## Rooms

Lights and speakers can be put in rooms (**Home**, **Rooms**, or **Edit rooms** on the
phone's Rooms tab): name a room, then tap the lights and speakers that stand
in it (each stands in one room). Every room has a switch, on **Party** and on the
phone's Rooms tab. Switch a room off (karaoke in the living room while
beer pong goes on in the game room) and:

- its lights fade over 5 seconds from the show to how they were before the show
  took them (their own color and brightness), and are then handed back, exactly
  as when the studio closes;
- its speakers mute at once. They are not faded: a Google speaker chimes at every
  volume change, so a fade was a string of beeps; muting is one change. Each
  one's own level is kept as it is: the app still shows it (marked *muted*)
  and its slider still sets it, for when the room is back. (A level set while
  muted is only kept, as setting a level on a Google speaker unmutes it.)

Switch it on again and the lights fade back into the show over 5 seconds while
the speakers unmute at their level. Chases and other effects that run
around the room skip the rooms that are off. A room left off stays off when the
studio starts again; when the studio quits, every speaker a room muted plays
again. The levels of muted speakers are kept in config.json (`room_muted`), so
only speakers a room muted are ever unmuted.

A light unticked in the studio is handed back at once. When the show takes a
light, it asks how the light is; that state is also kept in config.json
(`light_states`), so a light that does not answer on busy Wi-Fi still goes back
to how it was last time rather than staying on the show's last frame. A light
handed back gets its own brightness first, while the show still has it (the
show runs it at 100%), and only then leaves the show, so it comes back in its
own color at its own brightness instead of flashing at full brightness first.

The "now and then" extras are picked for each song from its own two colors: the
two hues farthest from both, either side of the middle of the wider gap between
them on the color wheel (purple and green get red and orange, red and blue get
lime and green), so they can be seen ahead of time on the phone.

## The party: someone else picks the music

Somebody runs a Spotify Jam from their phone, adding and reordering songs all
night, and the lights still know what is coming. Press **Start the party**.

**How it works.** Spotify plays on this PC. The studio listens to the PC's own
audio output, holds it in memory, and sends it to the Cast speakers about 90
seconds late (**The room hears it this far behind Spotify**, in Settings, Fine tuning; a
longer lead gives the analysis more of each song to work on). In that gap it studies music the room has not heard yet, so a drop
is on the timeline, with a buildup running into it, before anybody hears it.
Spotify is only ever asked what a remote control could ask: what is playing, how
far in, whether it is paused, what is queued. It is never asked for audio, and
no audio is written to disk: it exists only in a rolling memory buffer.

**Nothing is skipped.** The room can fall further behind as the night goes on (speakers slow
to start, a pause, a Wi-Fi hiccup). It then stays that far behind: no part of a song is ever left out
to catch up, as far as half an hour behind (the music it holds in memory). The next party
starts at the usual distance again.

**Where the distance comes from.** The studio holds a few seconds of music, then the speakers take their own
time to start playing what they are sent (3 to 7 seconds for a group of Google speakers, depending on which of them
leads it). `studio.log` says how it added up, about 20 seconds into a party, and says so again whenever the speakers
stop to buffer or the room falls further behind.

**Learning ahead: the room only seconds behind.** With spotDL installed (below),
the studio learns every queued song before it plays, so the room needs to be only
seconds behind Spotify instead of a whole song. For each song in the Spotify queue
(up to 12, the next to play first), the studio looks it up on YouTube Music by its
Spotify details (an album recording by one of its artists, its name, within 3 s of
its length) and has spotDL download that one. (spotDL's own YouTube Music search came
back empty for songs plainly there, and fell back to music videos.) Failing that,
spotDL's own pick, and then a search of YouTube that only takes the artist's own
channel (their "Topic" channel first, which carries the album audio), never a live
take, a cover or a remix; the full analysis runs on it, in a process of its own at below-normal priority
on at most four cores (the models on the GPU), so the lights and the music always
come first (about 45 s for a 3-minute song, while
the next one downloads). The copy is then kept in `shows/_party/copies`, so its show can
be reviewed and fixed later, and a song learned again (after an analysis update) is
learned from it with no download. Copies take up disk space: **Keep a copy of each song**
in Settings shows how much, can delete them, and can stop keeping them
(`"party_keep_youtube_copies": false`), leaving only the analysis, with the songs the party
learned by listening (`shows/_party/learned`).
A copy whose length is not within 4 seconds of Spotify's is another version and is
not used. The speakers only ever play Spotify's own audio, relayed as always; the
copy is never heard, so a music video's intro never reaches the room.

The copy and Spotify's audio are checked against each other by ear, so the show
lands on Spotify's beats: from 7 seconds into the song (before the room hears it,
when it is 7 or more seconds behind) the song is lined up, on a clear match only, otherwise at 14
seconds as before; and every 20 seconds while it plays, the last ten seconds heard
are checked against the same stretch of the copy (a fingerprint of the whole song
is kept for this), a small slip put right. If what Spotify plays does not sound like
the copy, at the start or part way (another edit), that song's show is built as it
plays from Spotify's audio, like a first listen, and the copy is not used again. A
copy that does not line up near Spotify's start (a video's intro, a few seconds more
silence) is searched for up to 10 seconds either way, from 30 seconds in, before it is
given up on. A download YouTube refuses (it does now and then) is tried again at once,
twice, and again five minutes later. A seek on the phone within a song learned ahead
(or one of your shows) keeps its show: it carries on from the new place, lined up again
by ear on what is heard after the seek. A
song playing that was not learned ahead (tapped directly, or one Spotify chose after
the queue) is a first listen; if its copy is learned while it plays, the full show
takes over from there.

When anything fails along the way (no copy found, the stems, the section model or the
genre model failing), the show is made regardless, from what did work. Why a model would
not start goes to `studio.log` and `models.log`, and it is tried again
every 2 minutes. **Learn songs ahead** in Settings, Fine tuning, turns it on or off (on wherever
spotDL is installed); with it on, the room stays only that far behind Spotify (5 s to start
with, at least 3), and no opening song is needed. A song playing before its copy is learned (the party just
started, a skip to a song not yet learned) is a stopgap: its main color glowing slowly
up and down (a 4 s swell, never dark), with nothing worked out from what is heard (not
even the beat), and all the effort on its copy: it is downloaded at once (past the
two-copies-on-disk limit) and analyzed at above-normal priority (every other song below
normal). What is heard is not kept; the full show takes over when the copy is learned,
about 20 s after the song starts. Less is livelier, at a cost: the
studio hears of a new song about a second late (Spotify is asked once a second), a
speaker holds only that much against a Wi-Fi hiccup, and below 7 s each song starts
on Spotify's clock and may shift a little when it is lined up by ear. 5 to 10 s hides
all of that. **Learn a playlist** learns songs the same way, from
copies, about a minute a song, without playing anything or tying up Spotify. Setup,
once (spotDL runs in its own Python so its packages never meet the studio's; it
needs ffmpeg, and Deno so YouTube's downloader can fetch every video):

```
py -3.12 -m venv .venv-spotdl
.venv-spotdl\Scripts\python -m pip install spotdl==4.5.2
.venv-spotdl\Scripts\spotdl --download-deno
```

Spotify's own audio is never downloaded: spotDL reads only a song's details from
Spotify. The copies come from YouTube, whose terms do not allow downloading.
A downloaded app sets all of this up by itself; from source, it is the steps above.

Recording and playback each run in a small process of their own, handing audio
to the studio through shared memory. The analysis is heavy Python work, and when
the audio shared a process with it, playback stalled and skipped and the lights,
which follow playback, lagged along with it. In their own processes the recorder
and player keep exact time however busy the studio gets.
They also ask Windows for real-time audio scheduling, while the models and the
analysis step down to low priority, so a busy analysis pass waits for the sound
card and the lights, never the other way round. If the studio is closed or
killed, they notice and exit instead of holding the sound device.

Each track is one of three kinds:

| | |
|---|---|
| **your show** | The track matches a show you built (by title and artist, or by length; or pin it yourself). Your show plays, lined up to the music by ear. |
| **learned** | The track has played through at a party before. The studio kept its analysis: beat grid, sections, drops, the riff and the fills. It gets a full auto-built show from the first beat. Numbers only are kept, in `shows/_party/learned/`. |
| **first listen** | Analyzed as it arrives. The show for the part the room has not reached is rebuilt every few seconds as more is learned; what is already playing is never changed under you. About half a minute in, the genre model has heard enough to pick the show style, and what is ahead is rebuilt in it. When it finishes it becomes *learned*. |

**Setting up (once).** All of Spotify's steps are in **Settings**, **Spotify**.

1. Spotify Premium is needed, since the studio pauses and resumes playback.
2. At [developer.spotify.com](https://developer.spotify.com/dashboard) create an
   app. In its settings add the Redirect URI that **Settings** shows you, exactly
   (`http://127.0.0.1:8765/api/spotify/callback`), tick *Web API* and *Web Playback
   SDK*, and under *User Management* add the email of every Spotify account that will
   sign in.
3. Paste the app's **Client ID** into **Settings** and press **Sign in to
   Spotify**. You sign in on Spotify's own page. There is no client secret; the
   studio keeps a refresh token in `config.json`, which is not in git.
4. Choose where Spotify plays, under **Spotify plays in** (Settings, Fine tuning):
   - **This app** (recommended). While the studio is open it is a
     Spotify speaker called **Light Show Studio**. It runs Spotify's official
     player (the Web Playback SDK) in a browser with no window at all, and
     keeps its sound away from the room by itself; the studio records it and
     plays it to the room late. There is nothing to install, route or set up:
     - **Windows** (Microsoft Edge): the studio picks an output you aren't using
       (S/PDIF, a monitor's HDMI, VB-Cable if you have it) and mutes it while the
       player runs, then puts it back. **Spotify plays into** in Fine tuning, or
       `party_hidden_output`, chooses one yourself. A computer with only one output needs
       [VB-Cable](https://vb-audio.com/Cable/) (free).
     - **Mac** (Google Chrome, macOS 14.2 or later): macOS asks once for permission
       to record audio.
     - **Linux** (Google Chrome, not distro Chromium): the studio makes a temporary
       output in PulseAudio or PipeWire.

     Pick Light Show Studio from your phone, or host a Spotify Jam with it and
     let others join and queue songs.

     While the studio runs, every Edge window plays into that output, so Edge you
     open yourself is silent too. When the studio closes it hands Edge back to
     your default output. If the studio crashes, Edge stays on it until the
     studio next closes normally, or until you change it back in Windows' sound
     settings (App volume and device preferences).

     Windows' own settings page is what sets an app's output; no program is
     meant to. The studio uses the same unofficial way that tools like
     EarTrumpet do, which a Windows update could break. **Party** says so
     if Windows refuses.

     With **Start by itself** on (Fine tuning), music starting on Light Show Studio
     starts a party with the settings used last time, so casting to it from your
     phone is all it takes. After **End the party** it waits for the music to be
     paused or started again before it starts one by itself.

     With **Always ready** on as well, the studio starts with your computer and
     waits in the background with no window, so Light Show Studio is always in
     Spotify's list of devices. Playing to it starts the party and opens the
     window on the song's live show, playing on the speakers picked under
     **Plays on**. Moving the music to another device in Spotify (your phone,
     or the speakers themselves) ends that party, leaves the music playing
     there, and closes the window, and so does closing the window yourself;
     either way the studio goes back to waiting rather than quitting. On
     Windows its icon sits in the notification area: click it to open the
     window, or right-click it and choose **Quit** to stop it until you next
     sign in. While it waits it keeps only the hidden
     player running: the lights, speakers and AI models are left alone until
     the next party. It needs the computer on and awake, and only your own
     Spotify account sees the device. Switch it off to have the window quit
     the studio again, and to remove it from your computer's startup.
   - **The Spotify app** on this computer. In Windows' Volume mixer, set the Spotify
     app's output to the hidden output (CABLE Input).
   To use another hidden output, set `party_hidden_output` in `config.json` to part
   of its name (`"S/PDIF"` for a PC's unused digital output).
5. Under **Plays on** (top of **Party**), choose where the delayed music is heard: a
   **Cast** speaker or group, **This computer**, or **Nowhere (preview)**, to watch the
   show build without sound. This computer plays on Windows' default output (pin another
   with **The room hears this computer on** in Fine tuning, or `party_room_output` in
   `config.json`). The studio refuses to start if the default output is the hidden one,
   since it would record its own delayed copy. The lights assume this computer's output is
   heard 0.3 s after it is sent; for Bluetooth headphones, which add their own delay, set
   `pc_output_offset_ms` in `config.json` (try 450).

**Casting.** When a Cast speaker is connected, the party plays on it, whether it
started by itself or was already running on this PC: the sound moves at the
point the room had reached. When the Cast goes away the sound comes back here.

**Cast over Wi-Fi.** The speaker may buffer up to 20 s ahead, so a Wi-Fi dropout
shorter than that goes unheard. If it loses the stream anyway and comes back for
it, the studio restarts the stream at the point the room had reached, so the
lights stay in step (the **Log** in Fine tuning says when this happens). A Cast speaker
that is not playing within 15 s (off, or on weak Wi-Fi) hands the room to this computer;
choose it under **Plays on** to try it again. The stream is raw audio: MP3 was tried to lighten
the Wi-Fi load, but the installed encoder (libsndfile 1.2.2) turned music into
noise.

**How the auto-built shows look.**

- **The drums lead.** First the song is pulled apart (Demucs, in the model
  environment, about 3 s a song on the GPU, in memory, never written to disk)
  into drums, bass, vocals and the rest. Kicks and snares are then found both in
  the full mix and in the drum track alone, and for each drum the studio keeps
  whichever is more believable (hits on a steady pattern at a sensible number per
  bar): separation makes most drums far clearer, but a clap can land among the
  "other" instruments and strums can leak into the drums. The drum track also
  says when the drums are playing at all, moment to moment: a hit at a moment the
  drum track is silent is dropped, the beat pulse goes only where the drums play,
  and a song whose drum track is near silent (under 10% of its level) **has no
  drums**: no kicks, no snares, and a calm, chill show unless a style is set by
  hand. A drumless song that swells (its loud parts, the top tenth two seconds at
  a time, reach 0.65 and half again its middle) stays calm, soft effects only, but
  its drops lift a little more, their motion livelier. (Such songs used to get a
  groove show, with flashes on the bass line; on The Wldlfe's *Heaven is a place*
  that was far too much.)
  A calm song's sparkle is
  **Starlight**: single segments glow up to white and fade away slowly, a few at
  a time at random spots along every strip and lamp, like stars coming out, over
  a soft color wash (a handful per 50 segments, each twinkling for a second or two; more
  and a little quicker in its louder parts, fewer and slower as it ends). Stars
  keep their full brightness however the rest of a section is dimmed. Other
  songs get stars in their cute parts only: an intro, breakdown, outro or verse
  with no drums playing and at most half as loud as the song gets (a soft
  intro, a hushed breakdown), the three quietest at most, so they stay special.
  Over 18 songs that was mostly intros, outros and the odd breakdown; songs that
  never go quiet (COIN, ELEY, The 1975) get none. Over 20 songs, 18 drum songs were all at 39% or more and the two drumless
  ones at 1-2%. Without the model environment the drums come from the mix alone.
  **The kicks and snares come from a drum transcriber.** Where the models run, ADTOF
  (Zehren et al., a small network trained on real songs with crowdsourced drum charts, in its
  PyTorch port, 3.6 MB; `drums_infer.py`, `drum_model.py`) hears the separated drum track and
  gives every kick, snare, hi-hat, tom and cymbal with the moment it starts; the kicks and
  snares are used, where the drum track is playing. On 79 drum songs (Oct 2026, 57 of them
  learned in the party) it agreed with a second, differently built transcriber (ADT_STR, 2026)
  at a median F 0.90 on kicks and 0.81 on snares, against 0.84 and 0.55 for the pattern
  finder below: better snares on 75 songs and worse on none, better kicks on 44 and worse on
  one (*Unfold*, 0.74 against 0.78). Its hits are on the attack, where the pattern finder's
  came a median 17 ms (kicks) and 34 ms (snares) late, up to a sixteenth; and it hears drums
  the pattern finder skipped (Hastings' *Take Mine*: no kick in the first 32 s; the snares in
  *Unfold*'s drop; Your Neighbors' *Fallin'*: 197 s of drums without a snare, now 26 s).
  It takes well under a second a song.
  The pattern finder still runs: its calibration (the kick's band, the cycle) is what the
  roll finder and `drum_calibration` read, and it finds the hits wherever the model cannot
  run (`kick_source` says which: `adtof`, `stem`, `mix`).
  The drum pattern is learned per song, in the song's own meter: four beats or
  three, in sixteenths or triplets (a shuffle, 6/8), decided from how tightly all
  its percussion gathers on each division of the beat and whether the kick's
  pattern comes round every 4 beats or every 3. The kick and snare are then
  calibrated per song: every song mixes its drums differently (a deep sub kick
  or a punchy 150 Hz one; a fat 200 Hz snare, a dry 3 kHz crack, a dubstep
  snare around 600 Hz). A drum pattern repeats bar after bar, so each frequency
  band's hits are laid over the sixteen sixteenths of a bar: the kick band is
  the low band whose pattern stands out most, the snare band the one that stands
  out where the kick does not land and stays quiet where only the kick does
  (hi-hats, on every eighth, have no standout places). A snare may also sit on
  top of a kick (dance music: a kick on every beat, a clap on 2 and 4): a kick
  place counts as a snare place where the band jumps far more, for the kick
  band's jump, than at the kick's other places. Every hit in those bands
  counts, rolls and fills included; a hit next to a kick counts as a snare only
  if its band jumps well beyond the kick's own share. Then a check: most real
  snares land on the pattern's places (a backbeat's twin half a bar away
  counts), so if under 60% do, the band was hearing a synth or a vocal and is
  dropped. Over 20 songs of different genres, 8 had a clear snare band and
  gained 1.5-2.5x the snares, concentrated on the backbeat; the rest kept the
  fixed bands; with the clap on top of the kick found as well, 3 more songs got
  one (Mansionz from 50 snares to 152). A song with no clear pattern falls back
  to fixed bands (the kick below 150 Hz; the snare by its crack plus the body a
  hi-hat lacks). The bands chosen are saved with the
  analysis (`drum_calibration`). Where a song's kick is consistent (a produced
  kick), its kicks are then found again by a fingerprint: the average shape of its
  confident kicks over their first 140 ms, from 20 to 400 Hz, which tells a kick
  from a bass note in the same range; songs with live, varied kicks keep the band
  detection, since each song measures how well its fingerprint separates.
  Beat pulse follows the hits: the kick blooms from the center, the snare from
  the ends. It goes only where there are drums (at least 4 hits, one every 4
  beats); a drumless breakdown gets none. A **buildup** is hits all around the
  room: each snare when it is a snare build (so it speeds up exactly as the roll
  does), else each kick and snare, else (no drums found) a build of beats,
  eighths and sixteenths, lights random stretches of the strips and lamps, more
  of them, brighter and snappier toward the drop, over a dim bed; a calm song's
  build is gentle, on the beat, two stretches at most. The lamps are stretches
  of the room there, not blooming on every hit, and the whole-strip strobes and
  bass swells stay out of buildups. The **Drum strobe** flashes on the hits
  themselves and nothing else, on the kicks in drops. How hard
  depends on the style: subtle for groove, clear for dance, full for rave, none
  for chill.
- **The bass.** With the bass separated out, the bass notes and the bass level
  come from the bass track alone, quick enough to follow a wobble. A drop's base
  layer breathes with it (clip setting **Follow the bass**: half for dance and
  rave, 30% for groove, none for chill): brighter as the bass swells, dimmer
  when it drops out for a beat.
- **Each song draws its own mix.** There is no look to pick: shows are made from
  five families of effects, each suited to a vibe, and every song draws its own
  beds, verse movers, motions and drop moves from them, the families as likely as
  they suit the song (its style, drive, brightness, key and genre):
  - *Haunted* (dark, minor, mid-tempo): embers and aurora, meteors and a
    bouncing comet, color battles in the drops.
  - *Neon club* (bright dance music): fast gradients and waves, ripples and
    chases, hyper chases and flashing chases in the drops.
  - *Dreamy* (soft and bright): color washes, aurora and twinkles, slow
    sparkles and orbits, never a flash.
  - *Rock show* (live-drum rock and indie): gradients and breathing, a scanner
    sweeping, an energy meter bouncing out from the center and random blocks in the
    drops.
  - *Storm* (hard, minor, driving): battles and halves, lightning and meteors.
  The family that fits best carries the song, close ones often join in, and any
  other may lend a move or two, so two rock songs are two different shows. A calm
  song draws soft things only, a song without drums never a rock show, and a
  dance or rave song rarely a gentle drop. The draw is seeded by the song, so a
  rebuild gives the same show. Each song uses the first three drop moves it drew
  that fit (in turn; the flashing ones only for dance and rave), and two motions
  (comets, sparkles, meteors, orbits, ripples, a bouncing comet, a scanner),
  alternating from drop to drop. Songs whose mix is mostly haunted and storm get
  thunder on the biggest hits. Over 44 learned songs, 41 drew different drops.
  **Stage steps** is one of the motions and verse movers too: the strip in
  eighths, each flashing in turn and fading, along the strip, back and forth or
  at random (each song its own order). What drifts over a song's intro,
  breakdowns and outro is drawn too: meteors, slow random stage steps, or a few
  sparkles. The hyper chase is for dance and rave drops only. Every strong lead
  moment of a drop or a hyped verse gets a one-hit (a sweep, a color slam, a
  white flash; ripples and sweeps in a calm song), in every style, a bar apart at
  least. A song's stars are white half the time, else its own colors or warm
  white. A buildup glows softly and brightens toward the drop (it never drops to
  black), with the build's hits on top. Motions that
  sweep the strip (comets, a scanner, a bounce, meteors, an orbit) are drawn half
  as often as the others, and stage steps a little less: over 57 songs, sweeps
  are 4 in 10 drop motions, and 7 songs got two.
- **Long strips and short lamps play different parts.** With both kinds ticked
  (a short lamp has a dozen segments or fewer, like a 7-segment floor lamp), the
  things that travel (comets, chases, sparkles, scanners) run on the long strips,
  where they have room to move, and the lamps play the drums: **Drum hits** makes
  the whole lamp bloom in the first color on every kick and the second on every
  snare. Two or more lamps (light poles in the room's corners) are a stereo pair,
  as on a stage: in a drop both hit together on everything, and elsewhere the
  first half of them (in the light order) take the kick and the rest the snare, a
  call and response across the room, each half as busy. In a buildup both poles
  flash on every snare.
- **Room view.** The small button at the top right of the light preview opens a
  window of its own showing the party rooms (the living room and the game room)
  as the party would see them, simulated: each room's light pole in its corner and
  its string lights overhead, live with the song, whichever lights are ticked. So
  testing on the Office strip alone, the whole party room can be watched. Shows
  are built for every light in a room that is on, ticked or not (their parts only
  play on them), so what the room view shows is the real show. It only draws; it
  never drives a light.
- **The room as one space, like a concert rig.** Most of the look is shared by every
  light, so the room feels like one thing. The effects that play the room as a
  whole place the lights by room: a light alone in its room (the Office, a test
  room) plays them by itself; the other rooms, next to each other, form the party
  space, a line from the first room's light pole in its corner, along its string
  lights overhead, to the next room's strings and its pole in the far corner (the
  first room is one side, the last the other). **Room sweep** sends a bright band
  across that line: the last bar of every buildup crosses the room twice into the
  drop. Rock and electronic songs get **big white hits**: the whole room white on
  the drop's first hit and on each 8-bar phrase a strong hit opens (never in a calm
  or a pop song). A long breakdown has a moody start: the party rooms' overhead strings
  fade out for two bars and the poles carry it alone (a light alone in its room,
  like the Office strip, stays lit). Where there are no drums the lamps breathe slowly in the other color.
  When a drop's base itself travels, the lamps get a color wash of their own
  under the drums. A clip for one kind of light is drawn in its half of the
  layer (strips on top, lamps below), and the clip inspector's **Lights** sets
  it by hand.
- **Ceiling-long strips play in zones.** A long strip (more than a dozen
  segments) runs the length of a ceiling, so a hit can land on one stretch of it
  and leave the rest dark: **Zone hits** splits each long strip into zones (5 to
  start) and counts a small lamp as one zone of its own. In a hard song's buildup
  (every snare build, and every other buildup otherwise) the first half is dark
  and each hit lights one zone somewhere in the room, never the same one twice
  running, so the light jumps strip to lamp to strip; then more stretches light
  per hit over a dim bed, and the drop lands out of a beat of black. The
  hits are the snares when there are plenty, else kick and snare, else (no drums
  found) a build of beats, then eighths, then sixteenths. Hard drops take turns
  between the whole-strip strobe and the ceiling split in halves (the kick on one
  half, the snare on the other); groove drops flash a fifth of each strip on the
  snare; verses land each snare on a quarter of the ceiling, going round.
- **Beats and bar lines come from Beat This.** Where the models run (a song
  file, a copy learned ahead), a trained model (Beat This, CPJKU) sets the tempo
  (fitted through the beats it hears: one steady tempo from its longest steady
  run, so a stretch it counts in double time cannot stretch it), the onsets then
  refine that tempo, the beats sit where the model hears them, nudged at most
  70 ms onto the attacks, and if they still sit clearly worse on the attacks than
  librosa's (the model on the off-beat) librosa's beats are taken. The bar lines (the yellow marks, every 4 beats: all songs are
  in four) are where most of the model's downbeats land. Past 135 bpm every other
  beat is kept, the half the downbeats are on (a beat is the pulse you nod to).
  librosa's tracker stands only when the model cannot run or hears no steady
  pulse. It fixed songs whose tempo was wrong (The Strike's *The Getaway*: a bar
  line every 5 real beats) and kept the hand-checked *If Youre Too Shy*'s bar
  lines to within 30 ms. The model lives in `.venv-songformer` (`beat_this`,
  checkpoint in `~/.cache/torch/hub`); its worker is `beats_infer.py`.
- **A drop starts where its bass comes in.** Loudness puts a drop on the bar line
  where the drums hit, but you hear the drop when the bass lands, which in many
  songs is a beat or a few later (Great Good Fine Ok's last drop: drums on the bar
  line, bass one beat after). So a drop whose bass is silent going in moves to the
  first beat of its first bar where the separated bass plays; one whose bass is
  already playing stays. Over 24 songs that moved 10 of 64 drops, by 1 to 3 beats.
  But a drop that comes out of a pause (quiet, then a sudden hit that stays loud)
  starts at the hit, even when the bass fills in a beat later (Baggy Jeans at 0:53).
  And a drop whose bass comes in a beat or two before the bar line (dropping out
  for a moment before it) starts where the bass comes in, if the song stays loud
  from there (Nightly's *the feeling* at 0:42.7, not 0:43.9).
- **Sections are checked against the drums and the hook**, on every analysis,
  saved ones too (so learned songs need no relearning):
  - where a song's hook (the riff it keeps coming back to) plays nearly only in
    its drops, a "drop" the hook never plays in and that has no snare backbeat is
    a verse, and so is one the hook never plays in while it marks two or more
    other drops, when its melody is clearly quieter than theirs (under 85%: James
    Ivy's *Last Star* at 0:43 and 1:59); and a long drop whose hook stops
    for 10 bars or more while the melody falls away is two drops with a verse
    between. Coldplay's *Higher Power*: verse at 0:14 (not 0:17), no drop at 0:52,
    the chorus at 1:43 (not 1:40), the bridge at 2:05 its own verse, the last
    chorus at 2:31;
  - an intro ends where the drums come in to stay, not a bar or two later;
  - a verse, breakdown or buildup starts where its music does, not in the second
    or two of quiet before it (the section before ringing out): *Settle Down*'s
    verse at 0:25.3, not 0:23 where the intro's riff stops;
  - the outro starts on the bar where the song lets go (the sound only dies away
    after it): *Settle Down*'s at 3:44.75, not a bar later;
  - and every section starts on a bar line (a downbeat, the yellow marks): a
    change heard a beat early, like a pickup hit before the drop, belongs to the
    bar it leads into. The rules always run from the sections as first found, so
    running them again gives the same answer and new rules reach old songs.
  - a breakdown with the drums playing through it (three quarters of it, with a
    backbeat) is a verse (*Baggy Jeans* 0:11 to 0:44);
  - a verse or breakdown that repeats a drop (its snares, and its hook at the
    same places with nearly its sound, or its sound almost exactly) is a drop:
    Nightly's *don't even think about it* at 1:30 is its 0:34 chorus again.
  **Re-detect** analyzes the song again from scratch with the newest analysis:
  everything saved for it is thrown away first.
- **A buildup where the snares build.** A drop with no buildup marked before it,
  where the snares do build into it (half again the song's usual backbeat in its
  last 2 or 4 bars, rolls counting: a rock song's steady snare on 2 and 4 is no
  build; at least 8 in 4 bars, the last 2 as busy as the 2 before, or at least 4
  in 2 bars), gets a buildup section over those bars: the section row says so, it
  can be moved or retyped like any other, and it is built as one. A drop that
  simply arrives (no snares building, or no drums) stays that way. Shows built
  before this have their lifts named buildups the same way when opened.
- **Drops are the brightest thing in a song.** Once a show is built it is looked
  at as the room would see it (twice a second, every light), and evened out: each
  drop gets most of the light of the brightest one (a quieter drop a little less,
  a dim one has its bed and motion turned up and a bed that sinks to black a
  floor), and every other section gets a share of the drops' light by how loud it
  is next to them (a quiet verse about half, a near-chorus up to 85%), never
  outshining the drop it leads to. A section brighter than its share is turned
  down; buildups, fades and stars are left alone.
- **Each song's own flavor.** A few effects only appear where a song has the
  thing they are made for, so a night of songs does not look the same all
  through (the separated tracks are what hear them; see `flavor.py`):
  - *Vocal spotlight*: where the singer is nearly alone (the voice loud, the
    instruments low, no drums), a soft warm glow in the middle of every strip
    swells with the voice; the four longest such moments of a song at most.
  - *Wobble*: where the bass track's level pulses steadily faster than the beat
    (1.5 to 8 wobbles a beat, found four bars at a time) and swells into each
    wobble rather than striking it (a bass playing separate notes at that speed
    is not a wobble), the drop's light opens out from the middle and closes again
    at the wobble's own speed. Over 20 songs: the EDM tracks' drops, and none of
    the indie, rock or grunge songs.
  - *808 glow*: a bass hit that holds, low (under about 110 Hz) and long (still
    at half its peak 0.35 s later), is an 808. In a hip-hop or trap song, where
    they are the song's sound, the room sinks into the song's main color on each
    one and it dies away as slowly as the 808 does (elsewhere a held bass note is
    just a held bass note).
  - *Hat ticks*: through a trap hi-hat roll (the drum track's top band at five
    or more hits a beat for half a beat or more) in a hip-hop, trap or
    electronic song, tiny white ticks race along the strip as fast as the roll
    (in a rock song the same thing is a drummer's fill).
  - *Candlelight*: an acoustic or folk song's quiet parts flicker warm and low,
    segment by segment, like a room lit by candles.
  - *Thunder* and *Heartbeat*, for the darkest looks (Haunted, Storm): the three
    biggest hits inside the drops get a double white flicker and a beat of
    black; an intro or breakdown where only a kick plays beats deep red on it, a
    strong pulse and a softer one just after.
  - *A key change*: when the song moves up a semitone or two in its last part
    and stays there (the key of every 8 s, by the Krumhansl profiles), the
    colors lift with it from there on (in two party colors, the pair swaps), with
    a white sweep where it happens.
  - *The finale*: the last drop gets a sweep in and everything a little
    brighter, and in a song that goes all out, *Fireworks*: rockets climb the
    strip and burst into falling sparks. Then the song's last hit holds in its
    main color and fades away slowly over the last bars.
  - *Glitch*: in an electronic song, the stutter edits (the music cut for under
    0.4 s mid-phrase, which the cut-to-black moment leaves alone) break the
    strip into jittering slices.
  A party's first listen gets all of these too: every pass adds what it has
  heard that is still ahead of the room, never twice, and the finale and a key
  change, which need the whole song, come once the party has heard its end (about
  a minute and a half before the room does).
- **Drum rolls.** In the drum track, a stretch where the hits above the kick come
  three or more to a beat, and twice as thick as the song's own groove, for a bar
  or more, is a roll. Its hits (as close as 46 ms) count as a buildup's hits,
  so the buildup speeds up exactly with the roll, and a roll that runs straight into a drop with no buildup marked
  becomes that drop's buildup. Steady sixteenth-note grooves are not rolls.
- **The song's moments.** The separated tracks also mark the moments a
  person would light by hand:
  - *Bass hits.* A drop built on a big, clear bass line (a bass hit on most
    beats, but not a steady eighth-note pulse) flashes with the bass instead of
    the kick: the bass track's attacks, on the eighth notes of the beat grid,
    where the bass is sounding. In REZZ and Grabbitz's *Someone Else*, the first
    drop's hand-placed red flashes were 27; this found 20 of them, plus 6 more.
    With strips and lamps both ticked, the strips take the bass and the lamps keep
    the drums.
  - *Audio cuts.* Where the whole mix drops to almost nothing for 0.2 to 4 s and
    comes back (against the level around it, so a quiet song's quiet parts do not
    count), the lights fade to black over the gap and return on a white flash with
    the music. A short stutter in the middle of a section is left alone; a cut of
    0.4 s or more, or one that runs into a new section, gets it.
  - *Entrances.* Where the synths and guitars come back after two bars away, on
    a bar line and away from a section change, a color slam marks it and the
    colors flip from there on.
  None of this goes into a calm song.
- **Tempo tops out at 135 bpm.** Anything faster is counted in half time, on the
  half of the beats the kick lands on.
- **Solid colors.** Every palette color is full saturation and brightness; greys
  become white or black.
- **Colors tonight.** On **Party** and the phone's Now tab, **Colors tonight** sets how
  every song is shown: **Your colors**, as **Two colors** you pick ahead of time (a primary
  and a secondary, say purple and green for a Halloween party) or **A pair each song**, from
  a set of pairs (purple/green, purple/orange, green/orange, red/blue to start), chosen by
  the song's vibe (soft or hard, minor or major, as learned the last time it played; new songs
  take turns) and never the same pair twice in a row, with **Rainbow for epic songs** giving a
  song that goes all out (rave, or a hard dance track with several drops) rainbow drops; or
  **Album art**, its album cover's colors (its dominant bright color and a second one from the
  cover); or **No limits**, every section its own palette. Each song in the room and in **Up
  next** has its own two color swatches: change them and that track keeps those colors whenever
  it plays again (↺ puts it back to the party's). In two colors the primary leads verses and
  drops, buildups and breakdowns swap to the secondary, and overlays take the other color of the
  pair, so nothing else comes in, except the extras: tick **Now and then, two more colors** and
  a few of the small accents (a hook strike, a spark, a sweep, a color slam, a meteor shower;
  about a third of them) take two more colors instead, picked from the song's own two (they are
  not shown: a song shows its two colors), unless the song is kept to **Just these two colors**
  (on its sheet), which also keeps it out of rainbow drops. Every color box opens sixteen solid
  colors instead of the system picker. The base, the comets and the drums stay in the two. A
  song with a show you made keeps that show's colors.
- **Dual comets** are for drops only.
- **Concert-style layers.** The bed (gradients, aurora, breathe) sets color and
  mood at about 30% (40% in drops); motion runs up to 85%; hits (beat pulse,
  strikes, flashes) own full brightness. The bed and motion *duck under the
  drums* (a per-clip setting): they dip on every kick and snare and swell back,
  so hits land on a dark strip. A buildup that runs into a drop ends in one beat
  of black, and the drop lands out of the dark.
- **Buildups only where the music climbs.** The run-in to a drop is a buildup
  only if its sound opens up (brightens) toward the drop; a song that just
  arrives at its chorus gets none. Songs learned by an older analysis are heard
  afresh the next time they play.
- **Main color.** In the Song panel (click empty timeline), pick a *Main color*
  and press *Rebuild*: the show is built around it and two neighboring hues,
  the way a party song is built around its album cover. *Auto* goes back to the
  automatic palettes. Setting it does not touch the show until you rebuild.
- **Contrast.** Effects that are mostly dark with bright things moving (comets,
  meteors, orbits, sparks, sweeps) take the opposite colors of the base under
  them: a comet over red is cyan-blue. Buildups and breakdowns run on the
  flipped palette, so the drop lands back on the song's own colors.
- **The lights dim with the music.** When the sound falls well below what is
  usual for its section (a gap in a drop, a sudden hush), every light falls with
  it, down to 4%, whatever the effects are doing. Quiet sections are only a
  little dimmer overall, never below 30%. Turn it off per show with *Dim with
  the music* in the Song panel.
- **A first listen rebuilds what changed.** When the analysis moves a section or
  changes its kind (a buildup that turns out to be a verse), that section is
  rebuilt, the one playing included, from the next beat.

**Starting a night: the opening song.** With **Learn songs ahead** off, a buffer only fills
while the room listens to something else, so the party opens with one of your saved shows
(**Open with** in Fine tuning). Press **Start the party**: the opener plays in the room with
its full show while Spotify plays, unheard, from the start of the party's first song. As the
opener ends, the speakers switch to the party, a whole opener behind, and stay that far behind
all night. So the lights hear each song about a song ahead of the room: songs up to the
opener's length are heard to their end before the room gets to them, and get their full show
from the first beat. A longer opener gives a longer lead.

- If Spotify starts late (nothing was up yet), the party simply stays as far behind
  as it got; it never adds silence later to make up the difference.
- A moment during the opener (the doorbell) has the speakers as usual; the party
  joins once it is over.
- Set **Open with** to *Nothing* to start the old way: the room waits in
  silence until the delay (90 s) has filled, then joins.
- A party that starts by itself (music started on Light Show Studio) opens the
  same way. **Learn a playlist** never does: it plays nothing in the room.

**What the phone does and how the room reacts.**

| On the phone | In the room |
|---|---|
| Add, remove, reorder the queue | Nothing to notice; it just works |
| Pause, resume | The speakers pause and resume within about a second, and the buffer is kept |
| Skip, or tap a different song | By default the room hears the skip when it gets there, the full delay later, like everything else, so the lights see the new song coming. Set *On a skip* to *Jump right away* for the room to join the new song in a second or two instead: that song then runs on a short lookahead, and a few seconds of quiet are added between the next songs until the delay is back. A change in a song's last 30 seconds always counts as the song ending |
| Let a song end | Seamless |

The phone shows what Spotify is playing, which is the delay ahead of the room.
If Spotify's crossfade is on, enter its length under **Spotify crossfade** in Fine tuning: the studio cannot
read it and needs it to tell a skip from a song that simply ended.

**Sync.** The speaker delay measured by the ordinary Cast sync check carries
over. **Sync check** in Settings, Fine tuning, measures it again against the relay's own
buffer. It listens until two clear readings agree, and says so rather than
guessing when the music is too repetitive to tell one beat from the next.

If the microphone sits in a room you don't want the party in, list it under `party_quiet_after_sync` in
`config.json`, for example `["Office", "Bedroom Home"]`. Everything listed plays while the party's sync check
listens, so the microphone can hear the music. Then a room named there switches off for the rest of the party
(its lights leave the show and its speakers mute), and a speaker named there mutes. All of it comes back when
the party ends.

**Silent demo.** **Silent demo** in Settings, Fine tuning, runs the whole thing on synthetic songs with a
pretend Spotify: no sound, no speakers, no sign-in. It is the quickest way to
see what a party looks like, and it is how the party is tested:

```bash
.venv\Scripts\python -m unittest tests.test_party
```

## How it works

`lightshow/govee_lan.py` is a small client for the Govee LAN API: discovery
by a scan to UDP 4001, sent to the multicast group 239.255.255.250 and also as
a broadcast on the home subnet (some networks pass no multicast at all: on one
with a VPN adapter installed, only the broadcast found anything), control on
UDP 4003, plus the binary
"razer" real-time protocol (`BB 00 len cmd data.. xor`, cmd `B1` = enable,
`B0` = per-LED colors). The light leaves real-time mode by itself after about
a minute without packets, so the show re-enables it periodically.

## Segment counts

Govee does not report how many zones a light has, so the studio cannot know whether a light has 6,
12 or 50 controllable segments: set each light's count in **Home**, **Lights**. Sending more
colors than the light has segments is harmless; the extras are ignored.

## Pinning to the taskbar

The studio's window is its own app on the taskbar, "Light Show Studio" with its
icon, not Chrome: right-click its taskbar button and choose *Pin to taskbar*. The
pinned button starts the whole studio (the same as the desktop shortcut). Windows
files windows by their app ID, and the studio sets its own on its window as it
opens (`lightshow/studio/window_identity.py`). If you pinned Chrome by accident
before, unpin that one.

## Priority for the lights on Wi-Fi

The studio marks its light packets as real-time traffic (DSCP 46), so an access
point that honors the mark (WMM, on by default in most) sends them ahead of other
traffic, such as a Cast stream. Windows drops marks set by ordinary programs, so
allow it once, in PowerShell run as administrator:

```powershell
New-NetQosPolicy -Name "Light Show Studio lights" -AppPathNameMatchCondition "pythonw.exe" -IPProtocolMatchCondition UDP -IPDstPortMatchCondition 4003 -DSCPAction 46 -NetworkProfile All
New-NetQosPolicy -Name "Light Show Studio lights console" -AppPathNameMatchCondition "python.exe" -IPProtocolMatchCondition UDP -IPDstPortMatchCondition 4003 -DSCPAction 46 -NetworkProfile All
```

It only applies to Python programs sending to port 4003, which is Govee's control
port. `/api/output` reports `wifi_priority: true` once the policy is there. To
undo it: `Remove-NetQosPolicy -Name "Light Show Studio lights*"`. This helps when
the lights compete with other traffic; it cannot fix a weak signal.

## Capturing what is playing on the PC instead of a mic

`sounddevice` on Windows does not expose WASAPI loopback devices. Options:
enable "Stereo Mix" in Windows sound settings and pick it with `-a "Stereo Mix"`,
use a virtual cable (VB-Cable) as the default output and pick its input here,
or route a physical output back into a line-in.

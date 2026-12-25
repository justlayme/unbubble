# Free Your Texts

The Unbubble ad, as source. The picture is one web page that draws every frame on a canvas, and the music is a Python script that writes it from the film's own cue list. There is no stock footage and there are no samples. The code scrolling behind the open door is the app's own Swift.

Watch it: open `index.html` in a browser (silent). Add `?w=1920&h=1080` for widescreen.

Make the video (needs Node, Python with numpy and scipy, and ffmpeg):

```bash
cd film && mkdir -p out
npm install --no-save playwright && npx playwright install chromium
node render.js events                          # cue list, written to events.json
python3 score.py                               # music, written to score.wav
node render.js 1080 1920 60 out/v.mp4 4        # vertical; use 1920 1080 for widescreen
ffmpeg -i out/v.mp4 -i score.wav -c:v copy -c:a aac -b:a 320k -t 96 out/film.mp4
./cut.sh out/film.mp4 out/30.mp4 0-9 24-26.5 32.5-36.5 42-44 48-50 52-55.5 60-61 63-64 85.5-90.5
```

| File | What it holds |
| --- | --- |
| `film.js` | Every scene, character and cue |
| `code.js` | Lines from the app's source, shown behind the door |
| `render.js` | Frames to video; `still W H 53,89 name-` writes single frames |
| `score.py` | The music and sound effects |
| `cut.sh` | Joins pieces into a shorter cut. Cuts land on beats: 120 BPM, one every half second |

Every claim on screen should be true of the version on the App Store. If a feature changes, change the film.

The film is GPL-3.0 like the rest of the repository. The VT323 font has its own license, in `OFL-VT323.txt`.

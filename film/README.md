# The film kit

What shoots the hero video, the nine screenshots and the link preview of the landing page, on demo data. Nothing here
is published: the `pages` workflow copies only `index.html`, `docs.html` and `img/`.

It plays the dashboard of a clone of `main` (`RW_TREE`), filled by `tests/fixtures/studio_states.py`.

```
cd film && npm i playwright-core && npx playwright-core install chromium
export RW_TREE=/path/to/a/clone/of/main PYTHONPATH=$RW_TREE:$RW_TREE/plugins/runwright

# the video: story.py fills story.db and serves it; film.js plays the story and records vid/*.webm
python3 story.py story.db seed --port 7843 &
node film.js
V=$(ls vid/*.webm)
ffmpeg -i $V -r 24 -c:v libx264 -pix_fmt yuv420p -crf 26 -movflags +faststart ../img/hero.mp4
ffmpeg -i $V -r 24 -c:v libvpx-vp9 -b:v 0 -crf 40 -an ../img/hero.webm
ffmpeg -i $V -vf "fps=8,scale=720:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" ../img/hero.gif
ffmpeg -ss 27.2 -i $V -frames:v 1 -q:v 3 ../img/hero-poster.jpg

# the nine screenshots, then the link preview (it frames img/run.jpg)
python3 $RW_TREE/tests/fixtures/studio_states.py busy/busy.db busy-machine --port 7845 &
node shots.js 'acme-labs/nudge-app#40' '#/platform/shipyard/workflows/plugin/build'
node og.js
```

- `story.py`: the story of issue #58 "Gift cards" in seven stages, from ready to merged, with a red proof on the way.
- `film.js`: the shooting script: the terminal (`terminal.html`), the issue (`issue.html`), then the Portfolio, the list
  of runs and the run, whose steps go by. It refreshes the dashboard every half second instead of every 3 seconds.
- `shots.js`, `og.html`, `og.js`: the screenshots of `img/` and `img/og.jpg`.

The hero GIF is also what the README of `main` shows.

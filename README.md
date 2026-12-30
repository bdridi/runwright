# Runwright landing page

This branch holds only the landing page of Runwright, apart from `main` so that nothing here ships with
`claude plugin install`. It shares no history with `main`.

- `index.html`: the landing page, one file, English by default with a French switch.
- `docs.html`: the documentation, one file, same switch (the choice is shared through `localStorage`).
- `img/`: dashboard screenshots, the hero video (`hero.webm`, `hero.mp4`, `hero.gif`, `hero-poster.jpg`) and the link preview (`og.jpg`), all from the demo database.
- `film/`: what shoots the video, the screenshots and the link preview (`film/README.md`); not published.
- `.github/workflows/pages.yml`: publishes the page to GitHub Pages on every push to this branch.

Preview locally: `python3 -m http.server 8000`.

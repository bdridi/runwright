# Runwright landing page

This branch holds only the landing page of Runwright, apart from `main` so that nothing here ships with
`claude plugin install`. It shares no history with `main`.

- `index.html`: the whole page, one file, English by default with a French switch.
- `img/`: dashboard screenshots.
- `.github/workflows/pages.yml`: publishes the page to GitHub Pages on every push to this branch.

Preview locally: `python3 -m http.server 8000`.

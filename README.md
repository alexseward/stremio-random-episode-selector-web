# 🎲 Stremio Random Episode Selector

Can't decide what to watch? This app picks a random episode from your list of TV shows and opens it directly in [Stremio Web](https://web.stremio.com).

## How it works

1. You maintain a list of shows (or use the defaults)
2. Hit **Roll** — the app picks a random show, then a random episode
3. Click **Open in Stremio Web** to start watching

The app looks up show metadata via IMDb and the Cinemeta API, so it always knows the correct seasons and episode names.

## Run it locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Run in GitHub Codespaces

Click **Code → Codespaces → New codespace** on the repo page. The devcontainer will install everything and launch the app automatically.

## Customise your show list

Edit `list.yaml` to set your default shows:

```yaml
series:
  - Breaking Bad
  - The Office
  - Peep Show
```

You can also restrict to specific seasons:

```yaml
series:
  - The Simpsons:
      seasons: [1, 10]
```

Or provide a known IMDb ID to skip the search:

```yaml
series:
  - Fawlty Towers:
      imdb_id: tt0072500
```

Shows can also be added and removed in the sidebar while the app is running (session only — won't change the file).

## Tech

- **[Streamlit](https://streamlit.io)** — UI framework
- **[Cinemagoer](https://cinemagoer.github.io)** — IMDb metadata lookup
- **[Cinemeta](https://v3-cinemeta.strem.io)** — Stremio episode data
- **Python 3.11+**


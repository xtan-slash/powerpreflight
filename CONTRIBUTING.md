# Contributing

Thanks for helping. Small changes are welcome.

## Set up

```bash
git clone https://github.com/xtan-slash/powerpreflight
cd powerpreflight
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .
python -m unittest discover -s tests
```

## Good ways to help

- Run it on your own robot and report anything that looks wrong or unclear.
- Add an example file for a real build you have **measured**.
- Pick an item from [ROADMAP.md](ROADMAP.md).

## Pull requests

- Add or update a test for any change in behaviour.
- A new check needs a `PPxxx` code, a row in the README and a short
  explanation of when it can be wrong.
- Numbers about a specific part need a link to its datasheet or another public
  source. To add a part, edit `src/powerpreflight/parts.toml` and say in its
  `note` what is assumed.
- Keep the project free of runtime dependencies unless there is a strong reason.
- The app and website share the screen in `src/powerpreflight/web/`; all sums stay
  in Python. Build the website with `python tools/build_site.py site`.

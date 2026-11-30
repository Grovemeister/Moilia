# Moilia backend

Normalized models, loose-spelling search, and two ways to serve it: a live JSON API (below), or a **static export**
(the plan: no server, publish the files on GitHub Pages).

## Everyday use: edit moilia.json, rebuild, push

`moilia.json` (and `glossary.csv`) are the files you edit - by hand, or with the OCR and glossary tools - exactly as before.
Put them in this folder, then **double-click `build.bat`** (or run `python manage.py build_site`). It rebuilds the database from
the two files and writes the finished site to `docs/`. The database is disposable: edits made in the admin are not kept by
this command, so pick one place to edit. Sample N in the JSON always gets id N, so a fix to one sample changes only that
sample's file in `docs/site_data/s/` (plus `index.json` if the fix changes the spelling of a searchable word). Add new samples
at the END of the JSON so the existing ones keep their numbers. To add data to an existing sample, add the key in the JSON:
`"title_en"`, `"video_url"`, `"notes"`, a new tag under `"tags"`, or `"en"` on a line.

**Tag names, descriptions and the map** come from `tags.json`, a third file next to `moilia.json`. A tag's spelling in
`moilia.json` is its permanent key (French first). Under it in `tags.json` you can add `"en"` (the English name), `"fr"` (a French
name that differs from the key), `"text"` (a description) and `"text_fr"` (a French description), and for a place `"coords"`
(copied from Wikipedia as `38°34′15″N 90°11′24″W`, or `"38.5708, -90.1903"`). `"_categories"` names the categories in both languages.
The option "Show titles & tags in French / English" switches every title, tag and category name at once; anything without a name
falls back to the key. To rename a tag itself (not just its display name) use find-and-replace in `moilia.json` AND in `tags.json`.
The build reports tags in `tags.json` that no sample has (usually a typo) and places that still have no coordinates. The map uses
Leaflet (in `corpus/js/vendor/`, loaded only when Browse is opened) with OpenStreetMap tiles, so it needs an internet connection.
Searching does not yet look at the English tag names.

    python manage.py build_site                      # uses moilia.json + glossary.csv in this folder, writes docs/
    cd docs ; python -m http.server 8001             # preview at http://localhost:8001
    git add . ; git commit -m "fix typo" ; git push  # publish

The Django admin and the live API below are optional extras, for when you want a form to edit in.

## Static export (publishing)

    python manage.py export_static --out docs                 # docs/index.html + docs/site_data/...
    python manage.py export_static --out docs --parity        # + site_data/parity.json, then:
    node corpus/js/check_parity.js docs/site_data             # JS engine must give the same answers as Python
    npm i jsdom && node corpus/js/smoke_page.js docs/site_data   # clicks through the real page (home, search, English, reader, Browse, About)

Commit `docs/` and publish it (GitHub Pages can serve the /docs folder). Workflow: edit in the admin / re-import -> `export_static` -> commit -> push.

| file | what | size on the current corpus (gzip) |
|---|---|---|
| `index.html` | the site (page source: `corpus/site/index.html`) | |
| `site_data/index.json` | search index: keys -> line ids, no transcript text | 57 KB |
| `site_data/glossary.json` | all glossary entries with precomputed keys | 25 KB |
| `site_data/samples.json`, `facets.json` | one small card per sample; filter values, places + coordinates | 2 KB |
| `site_data/s/<id>.json` | header + transcript of ONE sample, fetched only when a result is shown or opened | ~10 KB each |
| `site_data/moilia-core.js` | the search engine, no dependencies | 6 KB |

The page (`corpus/site/index.html`) is the v13 page with these changes only: search and filters run through `moilia-core.js`;
"Search in / Show titles in" options (French or English) under the search bar; a one-paragraph description beside the home
search bar; Browse and About pages (`#browse`, `#about`); loosely matched words are highlighted; results come 20 at a time.
Its stylesheet is unchanged except for an added block marked "v14 additions" and one rule extended (`.blurb` hidden on short screens).
If `site_data/` is missing it falls back to the old behaviour (moilia.json + glossary.csv next to the page, or demo data), and the
OCR tool's live preview still works in that old mode.

In a page: `const m = await Moilia.load('site_data/')`, `m.search({q:'petsit', lang:'fr'})`, `await m.sample(id)`,
`Moilia.hydrate(card, file)`, `m.lookup(word)`, `m.glossarySearch(q, lang)`, `m.hitsIn(id, {q, lang})`, `Moilia.wordRanges(text, q, lang)`.
(Serve over http; `fetch` does not work from `file://`.)

The JS engine is a port of `normalize.py` / `search.py` / `glossary.py`. `corpus/parity.py` asks Python ~900 questions
(example spellings, random corpus words and phrases, every filter, glossary searches, lookups) and the Node check demands
identical answers. The same check runs inside `python manage.py test corpus` when Node is installed.
A multi-word query means every word must appear in the line (not necessarily next to each other).

## Live API (optional, same rules)

    pip install -r requirements.txt
    python manage.py migrate
    python manage.py import_moilia path/to/moilia.json
    python manage.py import_glossary path/to/glossary.csv
    python manage.py createsuperuser
    python manage.py runserver          # admin at /admin/, API at /api/
    python manage.py test corpus

## API (all GET, JSON)
| url | returns |
|---|---|
| `/api/search?q=petsit&lang=fr` | one page of samples, up to `hits` matching lines each. Params: `lang` fr/en (what you search), `title_lang` fr/en (titles shown), `tag=Type:Conte` (repeat), `place=`, `state=`, `speaker=`, `page=`, `per_page=` (max 50), `hits=` |
| `/api/facets` | filter menu values with counts, places with lat/lng (for the city map) |
| `/api/samples/<id>` | header only: titles, tags, place, video, paragraph start positions |
| `/api/samples/<id>/lines?group=N` or `?position=P` | one paragraph of lines |
| `/api/glossary?q=&lang=` | glossary entries (corpus guesses never listed) |
| `/api/glossary/lookup?word=` | inline gloss for one transcript word |

## Search tiers (best first)
French: exact whole word > similar spelling (p'tsit/petsit, dz/d, ouè/oi) > dropped vowel (p'tsit/petit, ch'val/cheval) > part of a longer word > similar consonants.
English: exact word > stem match > via glossary headword > part of a word.
Rules live in `corpus/normalize.py`; the pair table that protects them is `corpus/tests/test_normalize.py`.

## Glossary precedence
official > published > corpus guess. A corpus guess is never listed in glossary search, only shown inline on a word when nothing better exists.

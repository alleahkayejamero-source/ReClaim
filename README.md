# ReClaim: Intelligent Lost and Found Matching and Recovery System

Flask + SQLite web application for a university campus. Runs fully offline.

## Run it (Windows, macOS or Linux, Visual Studio Code)

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. The first run creates `instance/reclaim.db` and loads sample campus data.
To reset the demo data: `flask --app app seed --reset`.

## Demo accounts (password `Reclaim@2026`)

| Role | Email |
|---|---|
| Student | maria.santos@csu-cc.example.ph (has a strong match waiting to be claimed) |
| Student | juan.delacruz@csu-cc.example.ph (claim under verification) |
| Student | mark.villanueva@csu-cc.example.ph (item ready for collection, sensitive wallet) |
| Lost and Found admin | admin@csu-cc.example.ph |
| System admin | sysadmin@csu-cc.example.ph |

Set `SHOW_DEMO_CREDENTIALS = False` in `config.py` before any real use.

## How matching works (`matching_engine.py`)

Six signals are combined into a 0 to 100 score (weights editable by the system admin):
text 30% (word and character TF-IDF with cosine similarity, plus a synonym map for English and Filipino terms such as *pitaka*, *susi*, *payong*),
image 25% (OpenCV colour histogram, perceptual hash, ORB keypoints), colour 15%, category 10%, location 10% (map distance), date 10%.
If a photo is missing its weight is shared by the other signals. Tiers: 85+ Very High, 70+ High, 50+ Possible, below 50 Low.
A score never confirms ownership: owners must answer private questions and an administrator decides.

## Project layout

```
app.py  config.py  database.py  matching_engine.py  image_processing.py  security.py  services.py  seed.py
models/   data access (users, items, notifications, stats)
routes/   auth, main, reports, claims, admin, sysadmin
templates/  static/css  static/js     instance/reclaim.db  instance/uploads
tests/test_matching.py   (python -m unittest discover tests -v)
```

## Notes

* Photos are stored in `instance/uploads` and served through access-checked routes, so photos of IDs and wallets are never public. Uploads are re-encoded (EXIF removed).
* Login, CSRF protection and role checks are implemented in `security.py` with Flask sessions (no extra packages).
* Charts and the campus map are drawn with built-in SVG code, so no CDN or internet is needed.

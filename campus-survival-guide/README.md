# Campus Survival Guide (Flask backend + your frontend)

```
campus-survival-guide/
├── backend/
│   ├── app.py            ← Flask API + serves the frontend
│   ├── requirements.txt
│   ├── campus.db         ← created automatically on first run
│   └── uploads/          ← Lost & Found photos (created automatically)
└── frontend/
    ├── index.html
    ├── style.css
    └── script.js
```

## Run
```bash
cd backend
python -m venv venv
venv\Scripts\activate          # Windows   (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
python app.py
```
Open **http://127.0.0.1:5000** (do not double-click index.html).

## Frontend ↔ backend map
| Frontend feature            | Endpoint                         |
|-----------------------------|----------------------------------|
| Announcements               | `GET /api/announcements`         |
| Open/Closed status badges   | `GET /api/status`                |
| Checklist save / load       | `PUT` / `GET` / `DELETE /api/checklist` |
| Lost & Found form + photo   | `POST /api/lost-found` (multipart) |

## Admin (needs header `X-Admin-Token`)
Set the token first:  `set ADMIN_TOKEN=mysecret` (Windows) / `export ADMIN_TOKEN=mysecret`

```bash
# add an announcement
curl -X POST http://127.0.0.1:5000/api/announcements -H "X-Admin-Token: mysecret" \
     -H "Content-Type: application/json" -d '{"title":"Holiday","body":"College closed Friday."}'
# see Lost & Found submissions (contain phone numbers, so not public)
curl http://127.0.0.1:5000/api/lost-found -H "X-Admin-Token: mysecret"
```
Other admin routes: `DELETE /api/announcements/<id>`, `PATCH /api/lost-found/<id>` with `{"resolved": true}`.

## Notes
- Office hours live in `OFFICE_HOURS` in `app.py`; keep them in step with the table in index.html.
- Time zone defaults to Asia/Kolkata (`CAMPUS_TZ` env var to change).
- Using VS Code Live Server (port 5500) also works; `script.js` calls Flask on port 5000 automatically.

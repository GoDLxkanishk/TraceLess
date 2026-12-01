# TraceLess Privacy Assessment

TraceLess includes per-user accounts: signup, login, logout, private assessment history, dashboard, insights and action plans.

## Run locally
1. Install Python 3.10+.
2. In this folder run: `python -m venv .venv`
3. Activate the virtual environment.
4. Install dependencies: `pip install -r requirements.txt`
5. Set a session secret (PowerShell): `$env:SECRET_KEY="replace-with-a-long-random-secret"`
6. Run: `python app.py`
7. Visit `http://127.0.0.1:5000`.

Users must register or log in before using assessment features. Each assessment record is associated with its user ID and routes filter by that ID. Existing assessment rows from before accounts were introduced are left unassigned (they are not shown to new accounts).

## Render deployment
The included `render.yaml` is configured for Render and a persistent disk mounted at `/var/data` for the SQLite database. It also asks Render to generate a `SECRET_KEY`. Review the deployment settings and confirm the persistent disk is available before deploying.

SQLite is suitable for a small demo or project. For a larger production app with concurrent users, consider PostgreSQL.

## Security notes
- Passwords are stored as Werkzeug password hashes, not plaintext.
- The app uses HTTP-only, SameSite=Lax session cookies.
- Set a unique, random `SECRET_KEY` in the host's environment settings. Do not share it or commit it.
- Existing unassigned records are not automatically attributed to any account.

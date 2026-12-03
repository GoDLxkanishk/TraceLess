import json
import os
import sqlite3
import shutil
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__, static_folder="static", template_folder="templates")
app.secret_key = os.environ.get("SECRET_KEY", "development-only-change-this-secret")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
if os.environ.get("FLASK_ENV") == "production":
    app.config["SESSION_COOKIE_SECURE"] = True

DATABASE = os.environ.get("DATABASE_PATH", str(Path(__file__).resolve().parent / "traceless.db"))


def get_db():
    conn = sqlite3.connect(DATABASE, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "info")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def init_db():
    Path(DATABASE).parent.mkdir(parents=True, exist_ok=True)
    # If deploying with a persistent disk path for the first time, copy the
    # bundled database into that disk so existing project data is retained.
    bundled_db = Path(__file__).resolve().parent / "traceless.db"
    target_db = Path(DATABASE)
    if not target_db.exists() and bundled_db.exists() and target_db.resolve() != bundled_db.resolve():
        shutil.copy2(bundled_db, target_db)
    with get_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS assessments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            created_at TEXT NOT NULL,
            score INTEGER NOT NULL CHECK(score BETWEEN 0 AND 100),
            level TEXT NOT NULL,
            categories TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )""")
        # Safe migration for databases created before user accounts existed.
        columns = {row[1] for row in conn.execute("PRAGMA table_info(assessments)")}
        if "user_id" not in columns:
            conn.execute("ALTER TABLE assessments ADD COLUMN user_id INTEGER REFERENCES users(id)")
        conn.execute("""CREATE TABLE IF NOT EXISTS action_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            assessment_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0, 1)),
            FOREIGN KEY(assessment_id) REFERENCES assessments(id) ON DELETE CASCADE
        )""")


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 8:
            flash("Enter your name and email, and use a password of at least 8 characters.", "error")
            return render_template("signup.html")
        try:
            with get_db() as conn:
                conn.execute("INSERT INTO users (name,email,password_hash,created_at) VALUES (?,?,?,?)",
                    (name, email, generate_password_hash(password), datetime.now().astimezone().isoformat(timespec="seconds")))
                user_id = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()["id"]
            # Keep the newly created account logged out.
            # The user must authenticate through the login page.
            session.clear()
            flash("Account created successfully! Please log in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("An account with that email already exists. Please log in.", "error")
    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with get_db() as conn:
            user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            next_url = request.args.get("next", "")
            if next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("dashboard"))
        flash("Email or password is incorrect.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))


@app.route("/assessment")
@login_required
def assessment():
    return render_template("assessment.html")


@app.route("/assess", methods=["POST"])
@login_required
def assess():
    questions = {"Social media exposure":"social", "Password habits":"password", "App permissions":"permissions",
                 "Personal information sharing":"sharing", "Phishing awareness":"phishing"}
    try:
        categories = {name: int(request.form[field]) for name, field in questions.items()}
    except (KeyError, ValueError, TypeError):
        return "Please answer all assessment questions correctly.", 400
    if any(value not in (0, 1, 2) for value in categories.values()):
        return "Invalid assessment answer.", 400
    score = round(sum(categories.values()) / 10 * 100)
    level = "High" if score >= 70 else "Moderate" if score >= 40 else "Low"
    advice = {"Social media exposure":"Review profile visibility and remove unnecessary personal details.",
              "Password habits":"Use unique passwords and consider a trusted password manager.",
              "App permissions":"Review permissions and revoke access you do not need.",
              "Personal information sharing":"Avoid publicly sharing contact details and real-time location.",
              "Phishing awareness":"Verify unexpected links and requests through official channels."}
    recommendations = [advice[name] for name, value in categories.items() if value > 0]
    with get_db() as conn:
        cursor = conn.execute("INSERT INTO assessments (user_id,created_at,score,level,categories) VALUES (?,?,?,?,?)",
            (session["user_id"], datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"), score, level, json.dumps(categories)))
        assessment_id = cursor.lastrowid
    return render_template("results.html", score=score, level=level, categories=categories,
                          recommendations=recommendations, assessment_id=assessment_id)


@app.route("/history")
@login_required
def history():
    with get_db() as conn:
        records = conn.execute("SELECT * FROM assessments WHERE user_id=? ORDER BY id DESC", (session["user_id"],)).fetchall()
    return render_template("history.html", records=records)


@app.route("/dashboard")
@login_required
def dashboard():
    with get_db() as conn:
        uid = session["user_id"]
        total = conn.execute("SELECT COUNT(*) FROM assessments WHERE user_id=?", (uid,)).fetchone()[0]
        average = conn.execute("SELECT AVG(score) FROM assessments WHERE user_id=?", (uid,)).fetchone()[0]
        latest = conn.execute("SELECT * FROM assessments WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
        records = conn.execute("SELECT * FROM assessments WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,)).fetchall()
    return render_template("dashboard.html", total=total, average=round(average) if average is not None else None,
                          latest=latest, records=records, chart_records=list(reversed(records)))


@app.route("/actions")
@login_required
def actions():
    advice = {"Social media exposure":("Review your profile visibility","Check which personal details are publicly visible."),
              "Password habits":("Strengthen your password habits","Use unique passwords for your important accounts."),
              "App permissions":("Audit app permissions","Revoke access that apps do not need."),
              "Personal information sharing":("Reduce public personal information","Review posts that reveal contact details or location."),
              "Phishing awareness":("Practice phishing awareness","Verify unexpected links and requests before responding.")}
    with get_db() as conn:
        latest = conn.execute("SELECT * FROM assessments WHERE user_id=? ORDER BY id DESC LIMIT 1", (session["user_id"],)).fetchone()
        if latest is None:
            return render_template("actions.html", records=[], total=0, completed=0,
                message="Complete a privacy assessment to generate your personalized actions.")
        categories = json.loads(latest["categories"])
        existing = conn.execute("SELECT COUNT(*) FROM action_items WHERE assessment_id=?", (latest["id"],)).fetchone()[0]
        if existing == 0:
            tasks = [(title, description, category) for category, value in categories.items() if value > 0
                     for title, description in [advice[category]]]
            if not tasks:
                tasks = [("Review privacy settings","Check your important account privacy settings regularly.","General privacy"),
                         ("Review account security","Check recovery options and enable two-factor authentication where available.","Account security")]
            conn.executemany("INSERT INTO action_items (assessment_id,title,description,category) VALUES (?,?,?,?)",
                [(latest["id"],title,description,category) for title,description,category in tasks])
        records = conn.execute("SELECT * FROM action_items WHERE assessment_id=? ORDER BY id", (latest["id"],)).fetchall()
    completed = sum(item["completed"] for item in records)
    return render_template("actions.html", records=records, total=len(records), completed=completed, message=None)


@app.route("/actions/toggle/<int:action_id>", methods=["POST"])
@login_required
def toggle_action(action_id):
    with get_db() as conn:
        latest = conn.execute("SELECT id FROM assessments WHERE user_id=? ORDER BY id DESC LIMIT 1", (session["user_id"],)).fetchone()
        if latest is None:
            return redirect(url_for("actions"))
        item = conn.execute("""SELECT ai.completed FROM action_items ai JOIN assessments a ON a.id=ai.assessment_id
                            WHERE ai.id=? AND a.user_id=? AND a.id=?""", (action_id, session["user_id"], latest["id"])).fetchone()
        if item is not None:
            conn.execute("UPDATE action_items SET completed=? WHERE id=?", (0 if item["completed"] else 1, action_id))
    return redirect(url_for("actions"))


@app.route("/insights")
@login_required
def insights():
    category_names = ["Social media exposure", "Password habits", "App permissions", "Personal information sharing", "Phishing awareness"]
    with get_db() as conn:
        uid = session["user_id"]
        total = conn.execute("SELECT COUNT(*) FROM assessments WHERE user_id=?", (uid,)).fetchone()[0]
        records = conn.execute("SELECT id,created_at,score,level,categories FROM assessments WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,)).fetchall()
        latest = conn.execute("SELECT id,score,level,categories FROM assessments WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
        action_stats = {"total":0,"completed":0}
        if latest:
            stats = conn.execute("SELECT COUNT(*) AS total,COALESCE(SUM(completed),0) AS completed FROM action_items WHERE assessment_id=?", (latest["id"],)).fetchone()
            action_stats = {"total":stats["total"],"completed":stats["completed"]}
    trend = [{"id":item["id"],"date":item["created_at"],"score":item["score"],"level":item["level"]} for item in reversed(records)]
    category_insights = []
    if latest:
        latest_categories = json.loads(latest["categories"])
        for name in category_names:
            value = latest_categories.get(name,0)
            category_insights.append({"name":name,"value":value,"percentage":round(value/2*100)})
    change = trend[-1]["score"]-trend[-2]["score"] if len(trend)>=2 else None
    return render_template("insights.html", total=total,latest=latest,trend=trend,category_insights=category_insights,
                           change=change,action_stats=action_stats)


init_db()

if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))

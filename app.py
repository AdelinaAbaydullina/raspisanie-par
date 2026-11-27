import os
import sqlite3
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, g, abort
from flask_session import Session
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config.update(
    SECRET_KEY="my-secret-key-123",
    SESSION_TYPE="filesystem",
    SESSION_PERMANENT=False,
    SESSION_USE_SIGNER=False,
    SESSION_FILE_DIR=os.path.join(app.root_path, "instance", "flask_session")

)
os.makedirs(app.config["SESSION_FILE_DIR"], exist_ok=True)
Session(app)

DATABASE = os.path.join(app.root_path, "instance", "schedule.db")
DAYS = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница"]

START_LESSONS = [
    ("Понедельник", "12:10 - 15:20", "Иностранный язык", "Алеева Г.Х."),
    ("Понедельник", "15:50 - 17:20", "Физическая культура", "Не указан"),
    ("Понедельник", "17:30 - 20:40", "Дисциплины по выбору: Введение в бэкенд-разработку", "Семенова С.В."),
    ("Вторник", "08:30 - 11:40", "Основы правоведения и противодействия коррупции", "Валиуллин Д.А."),
    ("Вторник", "12:10 - 13:40", "Иностранный язык", "Алеева Г.Х."),
    ("Среда", "12:10 - 13:40", "Базы данных", "Мулюков Р.И."),
    ("Среда", "15:50 - 17:20", "Иностранный язык", "Алеева Г.Х."),
    ("Четверг", "10:10 - 13:40", "Экономика", "Багаутдинова Н.Г."),
    ("Четверг", "16:00 - 17:30", "Элективные курсы по физической культуре и спорту", "Не указан"),
    ("Четверг", "17:30 - 19:00", "Основы разработки информационных систем", "Леухин А.Д."),
    ("Пятница", "10:10 - 11:40", "Основы профилактики и противодействия терроризму и экстремизму", "Сагдатуллина А.К."),
    ("Пятница", "15:50 - 17:20", "Базы данных", "Хайруллин А.Ф."),
    ("Пятница", "17:30 - 20:40", "Основы разработки информационных систем", "Усачева Е.С.")
]

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def init_db():
    os.makedirs(os.path.dirname(DATABASE), exist_ok=True)
    db = sqlite3.connect(DATABASE)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS teachers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
        UNIQUE(user_id, name)
    );
    CREATE TABLE IF NOT EXISTS lessons (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        teacher_id INTEGER NOT NULL,
        day TEXT NOT NULL,
        time TEXT NOT NULL,
        subject TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(teacher_id) REFERENCES teachers(id) ON DELETE RESTRICT
    );
    """)
    db.commit()
    db.close()

def login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Сначала войдите в аккаунт.")
            return redirect(url_for("login"))
        return func(*args, **kwargs)
    return wrapper

def get_teacher_id(user_id, name):
    db = get_db()
    db.execute("INSERT OR IGNORE INTO teachers (user_id, name) VALUES (?, ?)", (user_id, name))
    row = db.execute("SELECT id FROM teachers WHERE user_id=? AND name=?", (user_id, name)).fetchone()
    return row["id"]

def get_lesson(lesson_id):
    return get_db().execute("""
        SELECT l.id, l.day, l.time, l.subject, l.teacher_id, t.name AS teacher
        FROM lessons l JOIN teachers t ON l.teacher_id=t.id
        WHERE l.id=? AND l.user_id=?
    """, (lesson_id, session["user_id"])).fetchone()

def validate(day, time, subject, teacher):
    errors = []
    if day not in DAYS:
        errors.append("Выберите день недели из списка.")
    if not time:
        errors.append("Укажите время занятия.")
    if not subject:
        errors.append("Укажите название предмета.")
    elif len(subject) > 200:
        errors.append("Название предмета должно быть не длиннее 200 символов.")
    if not teacher:
        errors.append("Укажите преподавателя.")
    elif len(teacher) > 100:
        errors.append("Имя преподавателя должно быть не длиннее 100 символов.")
    return errors

@app.route("/")
@login_required
def index():
    search = request.args.get("search", "").strip()
    sql = """
        SELECT l.id, l.day, l.time, l.subject, t.name AS teacher
        FROM lessons l JOIN teachers t ON l.teacher_id=t.id
        WHERE l.user_id=?
    """
    params = [session["user_id"]]
    if search:
        sql += " AND l.subject LIKE ?"
        params.append("%" + search + "%")
    sql += """ ORDER BY CASE l.day
        WHEN 'Понедельник' THEN 1 WHEN 'Вторник' THEN 2
        WHEN 'Среда' THEN 3 WHEN 'Четверг' THEN 4
        WHEN 'Пятница' THEN 5 ELSE 6 END, l.time"""
    rows = get_db().execute(sql, params).fetchall()
    return render_template("index.html", lessons=rows, days=DAYS, search=search)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if len(username) < 3:
            flash("Имя пользователя должно содержать минимум 3 символа.")
            return render_template("register.html", username=username)
        if len(password) < 6:
            flash("Пароль должен содержать минимум 6 символов.")
            return render_template("register.html", username=username)
        db = get_db()
        try:
            cur = db.execute("INSERT INTO users(username, password_hash) VALUES (?, ?)",
                             (username, generate_password_hash(password)))
            user_id = cur.lastrowid
            for day, time, subject, teacher in START_LESSONS:
                db.execute("INSERT OR IGNORE INTO teachers(user_id, name) VALUES (?, ?)", (user_id, teacher))
                tr = db.execute("SELECT id FROM teachers WHERE user_id=? AND name=?",
                                (user_id, teacher)).fetchone()
                db.execute("""INSERT INTO lessons(user_id, teacher_id, day, time, subject)
                              VALUES (?, ?, ?, ?, ?)""",
                           (user_id, tr["id"], day, time, subject))
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            flash("Такое имя пользователя уже занято.")
            return render_template("register.html", username=username)
        session.clear()
        session["user_id"] = user_id
        session["username"] = username
        flash("Регистрация прошла успешно. Добавлено исходное расписание.")
        return redirect(url_for("index"))
    return render_template("register.html", username="")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Неправильное имя пользователя или пароль.")
            return render_template("login.html", username=username)
        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        return redirect(url_for("index"))
    return render_template("login.html", username="")

@app.route("/logout")
def logout():
    session.clear()
    flash("Вы вышли из аккаунта.")
    return redirect(url_for("login"))

@app.route("/lessons/add", methods=["GET", "POST"])
@login_required
def add_lesson():
    values = {"day": DAYS[0], "time": "", "subject": "", "teacher": ""}
    errors = []
    if request.method == "POST":
        values = {key: request.form.get(key, "").strip()
                  for key in ("day", "time", "subject", "teacher")}
        errors = validate(**values)
        if not errors:
            db = get_db()
            teacher_id = get_teacher_id(session["user_id"], values["teacher"])
            db.execute("""INSERT INTO lessons(user_id, teacher_id, day, time, subject)
                          VALUES (?, ?, ?, ?, ?)""",
                       (session["user_id"], teacher_id, values["day"], values["time"], values["subject"]))
            db.commit()
            flash("Занятие добавлено.")
            return redirect(url_for("index"))
    return render_template("add.html", days=DAYS, errors=errors, **values)

@app.route("/lessons/<int:lesson_id>")
@login_required
def detail(lesson_id):
    lesson = get_lesson(lesson_id)
    if lesson is None:
        abort(404)
    return render_template("detail.html", lesson=lesson)

@app.route("/lessons/<int:lesson_id>/edit", methods=["GET", "POST"])
@login_required
def edit_lesson(lesson_id):
    lesson = get_lesson(lesson_id)
    if lesson is None:
        abort(404)
    values = {"day": lesson["day"], "time": lesson["time"],
              "subject": lesson["subject"], "teacher": lesson["teacher"]}
    errors = []
    if request.method == "POST":
        values = {key: request.form.get(key, "").strip()
                  for key in ("day", "time", "subject", "teacher")}
        errors = validate(**values)
        if not errors:
            db = get_db()
            teacher_id = get_teacher_id(session["user_id"], values["teacher"])
            db.execute("""UPDATE lessons SET day=?, time=?, subject=?, teacher_id=?
                          WHERE id=? AND user_id=?""",
                       (values["day"], values["time"], values["subject"],
                        teacher_id, lesson_id, session["user_id"]))
            db.commit()
            flash("Занятие изменено.")
            return redirect(url_for("detail", lesson_id=lesson_id))
    return render_template("edit.html", lesson=lesson, days=DAYS, errors=errors, **values)

@app.route("/lessons/<int:lesson_id>/delete", methods=["POST"])
@login_required
def delete_lesson(lesson_id):
    db = get_db()
    cur = db.execute("DELETE FROM lessons WHERE id=? AND user_id=?",
                     (lesson_id, session["user_id"]))
    db.commit()
    if cur.rowcount == 0:
        abort(404)
    flash("Занятие удалено.")
    return redirect(url_for("index"))

@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404

init_db()

if __name__ == "__main__":
    app.run(debug=True)
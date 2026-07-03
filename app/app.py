"""
DILWL Campus LMS  -  a lightweight "mini-Moodle" built with Flask.

For ITP4122 project (follows mythink.pdf Day 3):
  * Docker web app that connects to a centralised DB (MySQL / AWS RDS).
  * Login -> Dashboard (My Courses) -> Course page (view / enrol / drop students)
    => clearly demonstrates GET and UPDATE against the DB across 3 tables.
  * Stateless: session lives in a signed cookie, so N identical pods can sit
    behind a Load Balancer and scale horizontally (HPA friendly).
  * DB creds + SECRET_KEY come from ENV / Kubernetes Secret (never hard-coded).

Run locally:   flask --app app run           (SQLite fallback, no MySQL needed)
In Docker:     gunicorn -b 0.0.0.0:5000 --preload -w 3 app:app
"""
import os
import socket
import time
from functools import wraps

from flask import (Flask, render_template, request, redirect, url_for,
                   session, jsonify, flash, abort)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from config import config_by_name

# ---------------------------------------------------------------------------
# Configuration lives in config.py. Choose it with APP_CONFIG (default: development).
# All secrets (DB_PASSWORD, FLASK_SECRET_KEY) still come from ENV / K8s Secret.
# ---------------------------------------------------------------------------
app = Flask(__name__)
app.config.from_object(config_by_name[os.getenv("APP_CONFIG", "development")])
db = SQLAlchemy(app)


# ---------------------------------------------------------------------------
# Models (the centralised DB schema)
# ---------------------------------------------------------------------------
class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    name = db.Column(db.String(80), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student")  # admin/teacher/student
    enrollments = db.relationship("Enrollment", backref="user",
                                  cascade="all, delete-orphan")

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)


class Course(db.Model):
    __tablename__ = "courses"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)    # e.g. ITP4122
    title = db.Column(db.String(120), nullable=False)
    teacher = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(255), default="")
    enrollments = db.relationship("Enrollment", backref="course",
                                  cascade="all, delete-orphan")


class Enrollment(db.Model):
    __tablename__ = "enrollments"
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey("courses.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    __table_args__ = (db.UniqueConstraint("course_id", "user_id"),)


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def current_user():
    uid = session.get("uid")
    return User.query.get(uid) if uid else None


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if not current_user():
            return redirect(url_for("login", next=request.path))
        return view(*a, **kw)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        u = current_user()
        if not u or u.role not in ("admin", "teacher"):
            abort(403)
        return view(*a, **kw)
    return wrapped


@app.context_processor
def inject_user():
    return {"user": current_user(), "pod": socket.gethostname()}


# ---------------------------------------------------------------------------
# S3 helpers (serverless file storage). Credentials come from the environment
# or, on EC2/EKS, automatically from the instance/LabRole (boto3 default chain).
# ---------------------------------------------------------------------------
def s3_client():
    import boto3
    return boto3.client("s3", region_name=app.config.get("AWS_REGION", "us-east-1"))


def list_course_files(course_id):
    """Return [{name,url,size}] for files stored under this course's S3 prefix."""
    bucket = app.config.get("S3_BUCKET")
    if not bucket:
        return []
    try:
        s3 = s3_client()
        prefix = f"course-{course_id}/"
        resp = s3.list_objects_v2(Bucket=bucket, Prefix=prefix)
        files = []
        for obj in resp.get("Contents", []):
            url = s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket, "Key": obj["Key"]},
                ExpiresIn=3600)
            files.append({"name": obj["Key"][len(prefix):],
                          "url": url, "size": obj["Size"]})
        return files
    except Exception as exc:                       # bucket missing / no creds
        print(f"[s3] list failed: {exc}", flush=True)
        return []


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return redirect(url_for("dashboard") if current_user() else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = User.query.filter_by(username=request.form["username"].strip()).first()
        if u and u.check_password(request.form["password"]):
            session["uid"] = u.id
            return redirect(request.args.get("next") or url_for("dashboard"))
        flash("Invalid username or password.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user()
    courses = Course.query.order_by(Course.code).all()
    my_ids = {e.course_id for e in u.enrollments}
    return render_template("dashboard.html", courses=courses, my_ids=my_ids)


@app.route("/courses/<int:course_id>")
@login_required
def course_detail(course_id):
    course = Course.query.get_or_404(course_id)
    students = (User.query.join(Enrollment, User.id == Enrollment.user_id)
                .filter(Enrollment.course_id == course_id)
                .order_by(User.name).all())
    enrolled = any(e.course_id == course_id for e in current_user().enrollments)
    return render_template("course.html", course=course,
                           students=students, enrolled=enrolled,
                           s3_enabled=bool(app.config.get("S3_BUCKET")),
                           files=list_course_files(course_id))


@app.route("/courses/<int:course_id>/upload", methods=["POST"])
@login_required
def upload_file(course_id):
    """Serverless: store an uploaded course file in S3 (not on the pod disk)."""
    Course.query.get_or_404(course_id)
    bucket = app.config.get("S3_BUCKET")
    if not bucket:
        flash("S3 is not configured (set S3_BUCKET).")
        return redirect(url_for("course_detail", course_id=course_id))
    f = request.files.get("file")
    if not f or f.filename == "":
        flash("No file selected.")
        return redirect(url_for("course_detail", course_id=course_id))
    key = f"course-{course_id}/{secure_filename(f.filename)}"
    try:
        s3_client().upload_fileobj(f, bucket, key)
        flash(f"Uploaded '{f.filename}' to S3.")
    except Exception as exc:
        flash(f"S3 upload failed: {exc}")
    return redirect(url_for("course_detail", course_id=course_id))


@app.route("/courses/<int:course_id>/enrol", methods=["POST"])
@login_required
def enrol(course_id):
    """UPDATE the DB: add the current user to a course."""
    Course.query.get_or_404(course_id)
    u = current_user()
    if not Enrollment.query.filter_by(course_id=course_id, user_id=u.id).first():
        db.session.add(Enrollment(course_id=course_id, user_id=u.id))
        db.session.commit()
    return redirect(url_for("course_detail", course_id=course_id))


@app.route("/courses/<int:course_id>/drop", methods=["POST"])
@login_required
def drop(course_id):
    """UPDATE the DB: remove the current user from a course."""
    u = current_user()
    e = Enrollment.query.filter_by(course_id=course_id, user_id=u.id).first()
    if e:
        db.session.delete(e)
        db.session.commit()
    return redirect(url_for("course_detail", course_id=course_id))


@app.route("/courses", methods=["POST"])
@admin_required
def add_course():
    """UPDATE the DB: create a course (admin/teacher only)."""
    code = request.form["code"].strip().upper()
    title = request.form["title"].strip()
    teacher = request.form["teacher"].strip()
    if code and title and teacher and not Course.query.filter_by(code=code).first():
        db.session.add(Course(code=code, title=title, teacher=teacher))
        db.session.commit()
    return redirect(url_for("dashboard"))


@app.route("/api/courses")
def api_courses():
    """JSON API - handy for Postman screenshots in the report."""
    return jsonify([
        {"code": c.code, "title": c.title, "teacher": c.teacher,
         "students": len(c.enrollments)}
        for c in Course.query.order_by(Course.code).all()
    ])


# ---- Health probes used by Kubernetes liveness/readiness -----------------
@app.route("/healthz")
def healthz():
    return {"status": "ok", "pod": socket.gethostname()}, 200


@app.route("/readyz")
def readyz():
    try:
        db.session.execute(db.text("SELECT 1"))
        return {"status": "ready"}, 200
    except Exception as exc:                       # pragma: no cover
        return {"status": "not-ready", "error": str(exc)}, 503


# ---------------------------------------------------------------------------
# One-time DB bootstrap + seed data (runs once in gunicorn master --preload)
# ---------------------------------------------------------------------------
def init_db():
    # Pods / compose can start before the DB accepts connections -> retry.
    last_err = None
    for attempt in range(1, 31):                   # ~ up to 60s
        try:
            with app.app_context():
                db.session.execute(db.text("SELECT 1"))
            break
        except Exception as exc:
            last_err = exc
            print(f"[init_db] DB not ready ({attempt}/30): {exc}", flush=True)
            time.sleep(2)
    else:
        raise RuntimeError(f"DB never became reachable: {last_err}")

    with app.app_context():
        db.create_all()

        if User.query.count() == 0:
            admin = User(username="admin", name="System Admin", role="admin")
            admin.set_password("admin123")
            teacher = User(username="teacher", name="Wai Kit Cheung", role="teacher")
            teacher.set_password("teach123")
            s1 = User(username="student", name="Chan Tai Man", role="student")
            s1.set_password("study123")
            s2 = User(username="mary", name="Wong Siu Ming", role="student")
            s2.set_password("study123")
            db.session.add_all([admin, teacher, s1, s2])

        if Course.query.count() == 0:
            db.session.add_all([
                Course(code="ITP4122", title="Cloud System Operations",
                       teacher="Wai Kit Cheung",
                       description="VPC, Docker, Kubernetes and AWS on the cloud."),
                Course(code="ITP4123", title="Server Administration",
                       teacher="H. Li", description="Linux and Windows server ops."),
                Course(code="ITE4103", title="IT Professionalism",
                       teacher="Nga Ling Li", description="Ethics and IT in society."),
            ])
        db.session.commit()

        # Seed one sample enrolment so the course page isn't empty
        if Enrollment.query.count() == 0:
            stu = User.query.filter_by(username="student").first()
            crs = Course.query.filter_by(code="ITP4122").first()
            if stu and crs:
                db.session.add(Enrollment(user_id=stu.id, course_id=crs.id))
                db.session.commit()

        # Drop pooled connections so each forked worker opens its own.
        db.engine.dispose()


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)

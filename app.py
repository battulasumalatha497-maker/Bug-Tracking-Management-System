
from flask import Flask, render_template, request, redirect, flash, session
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash
import os
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY")

MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")


# Database Connection
def get_db():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password=MYSQL_PASSWORD,
        database="bug_tracking_db",
        port=3306
    )


# Home
@app.route("/")
def home():
    if "user_id" in session:
        return redirect("/dashboard")
    return redirect("/login")


# Register
@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "")

        if not name or not email or not password:
            flash("Please fill all fields.")
            return redirect("/register")

        if role not in ["tester", "developer"]:
            flash("Please select a valid role.")
            return redirect("/register")

        if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect("/register")

        db = None
        cursor = None

        try:
            db = get_db()
            cursor = db.cursor()

            hashed_password = generate_password_hash(password)

            cursor.execute(
                """
                INSERT INTO users(name, email, password, role)
                VALUES(%s, %s, %s, %s)
                """,
                (name, email, hashed_password, role)
            )

            db.commit()
            flash("Registration successful! Please login.")
            return redirect("/login")

        except mysql.connector.IntegrityError:
            if db:
                db.rollback()
            flash("Email already registered.")

        except mysql.connector.Error as e:
            if db:
                db.rollback()
            print("Database Error:", e)
            flash("Database connection failed.")

        finally:
            if cursor:
                cursor.close()
            if db and db.is_connected():
                db.close()

    return render_template("register.html")


# Login
@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = None
        cursor = None

        try:
            db = get_db()
            cursor = db.cursor(dictionary=True)

            cursor.execute(
                "SELECT * FROM users WHERE email=%s",
                (email,)
            )

            user = cursor.fetchone()

            if user and check_password_hash(user["password"], password):

                session.clear()
                session["user_id"] = user["id"]
                session["name"] = user["name"]
                session["role"] = user["role"]

                flash("Login successful!")
                return redirect("/dashboard")

            flash("Invalid email or password.")

        except mysql.connector.Error as e:
            print("Database Error:", e)
            flash("Unable to connect to MySQL.")

        finally:
            if cursor:
                cursor.close()
            if db and db.is_connected():
                db.close()

    return render_template("login.html")


# Dashboard
@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        return redirect("/login")

    return render_template(
        "dashboard.html",
        name=session["name"],
        role=session["role"]
    )


# Report a Bug
@app.route("/report-bug", methods=["GET", "POST"])
def report_bug():

    if "user_id" not in session:
        return redirect("/login")

    if request.method == "POST":

        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        priority = request.form.get("priority", "")

        if not title or not description:
            flash("Please fill all fields.")
            return redirect("/report-bug")

        if priority not in ["Low", "Medium", "High", "Critical"]:
            flash("Please select a valid priority.")
            return redirect("/report-bug")

        db = None
        cursor = None

        try:
            db = get_db()
            cursor = db.cursor()

            cursor.execute(
                """
                INSERT INTO bugs
                (title, description, priority, reported_by)
                VALUES (%s, %s, %s, %s)
                """,
                (title, description, priority, session["user_id"])
            )

            db.commit()

            flash("Bug reported successfully!")
            return redirect("/dashboard")

        except mysql.connector.Error as e:

            if db:
                db.rollback()

            print("Database Error:", e)
            flash("Unable to save bug. Please try again.")

        finally:

            if cursor:
                cursor.close()

            if db and db.is_connected():
                db.close()

    return render_template("report_bug.html")


# All Bugs
@app.route("/all-bugs")
def all_bugs():

    if "user_id" not in session:
        return redirect("/login")

    db = None
    cursor = None

    try:
        db = get_db()
        cursor = db.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT id, title, description, priority, status
            FROM bugs
            ORDER BY created_at DESC
            """
        )

        bugs = cursor.fetchall()

        return render_template("all_bugs.html", bugs=bugs)

    except mysql.connector.Error as e:

        print("Database Error:", e)
        return "Unable to load bugs. Please check database connection."

    finally:

        if cursor:
            cursor.close()

        if db and db.is_connected():
            db.close()


# Assign Bugs
@app.route("/assign-bugs", methods=["GET", "POST"])
def assign_bugs():

    if "user_id" not in session:
        return redirect("/login")

    if session["role"] != "tester":
        return "Only testers can assign bugs."

    db = None
    cursor = None

    try:
        db = get_db()
        cursor = db.cursor(dictionary=True)

        if request.method == "POST":

            bug_id = request.form.get("bug_id")
            developer_id = request.form.get("developer_id")

            if not bug_id or not developer_id:
                flash("Please select a bug and developer.")

            else:

                cursor.execute(
                    "SELECT id FROM bugs WHERE id = %s",
                    (bug_id,)
                )
                bug = cursor.fetchone()

                cursor.execute(
                    """
                    SELECT id FROM users
                    WHERE id = %s AND role = 'developer'
                    """,
                    (developer_id,)
                )
                developer = cursor.fetchone()

                if not bug:
                    flash("Bug not found.")

                elif not developer:
                    flash("Invalid developer selected.")

                else:
                    cursor.execute(
                        """
                        UPDATE bugs
                        SET assigned_to = %s
                        WHERE id = %s
                        """,
                        (developer_id, bug_id)
                    )

                    db.commit()
                    flash("Bug successfully assigned!")

        cursor.execute(
            """
            SELECT id, title, status
            FROM bugs
            ORDER BY created_at DESC
            """
        )
        bugs = cursor.fetchall()

        cursor.execute(
            """
            SELECT id, name
            FROM users
            WHERE role = 'developer'
            ORDER BY name
            """
        )
        developers = cursor.fetchall()

        return render_template(
            "assign_bugs.html",
            bugs=bugs,
            developers=developers
        )

    except mysql.connector.Error as e:

        if db:
            db.rollback()

        print("Database Error:", e)
        return "Unable to assign bug. Check database connection."

    finally:

        if cursor:
            cursor.close()

        if db and db.is_connected():
            db.close()


# Update Bug Status
@app.route("/update-status", methods=["GET", "POST"])
def update_status():

    if "user_id" not in session:
        return redirect("/login")

    db = None
    cursor = None

    try:
        db = get_db()
        cursor = db.cursor(dictionary=True)

        if request.method == "POST":

            bug_id = request.form.get("bug_id")
            status = request.form.get("status")

            if not bug_id or status not in [
                "Open", "In Progress", "Resolved", "Closed"
            ]:
                flash("Please select a valid bug and status.")

            else:

                cursor.execute(
                    "SELECT id FROM bugs WHERE id = %s",
                    (bug_id,)
                )

                bug = cursor.fetchone()

                if bug:

                    cursor.execute(
                        """
                        UPDATE bugs
                        SET status = %s
                        WHERE id = %s
                        """,
                        (status, bug_id)
                    )

                    db.commit()
                    flash("Bug status updated successfully!")

                else:
                    flash("Bug not found.")

        cursor.execute(
            """
            SELECT id, title, status
            FROM bugs
            ORDER BY created_at DESC
            """
        )

        bugs = cursor.fetchall()

        return render_template(
            "update_status.html",
            bugs=bugs
        )

    except mysql.connector.Error as e:

        if db:
            db.rollback()

        print("Database Error:", e)
        return "Unable to update bug status."

    finally:

        if cursor:
            cursor.close()

        if db and db.is_connected():
            db.close()


# Bug Details
@app.route("/bug-details", methods=["GET", "POST"])
def bug_details():

    if "user_id" not in session:
        return redirect("/login")

    db = None
    cursor = None
    selected_bug = None

    try:
        db = get_db()
        cursor = db.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT id, title
            FROM bugs
            ORDER BY created_at DESC
            """
        )

        bugs = cursor.fetchall()

        if request.method == "POST":

            bug_id = request.form.get("bug_id")

            if bug_id:

                cursor.execute(
                    """
                    SELECT
                        b.id,
                        b.title,
                        b.description,
                        b.priority,
                        b.status,
                        b.created_at,
                        reporter.name AS reporter_name,
                        developer.name AS developer_name
                    FROM bugs b
                    LEFT JOIN users reporter
                        ON b.reported_by = reporter.id
                    LEFT JOIN users developer
                        ON b.assigned_to = developer.id
                    WHERE b.id = %s
                    """,
                    (bug_id,)
                )

                selected_bug = cursor.fetchone()

                if not selected_bug:
                    flash("Bug not found.")

        return render_template(
            "bug_details.html",
            bugs=bugs,
            selected_bug=selected_bug
        )

    except mysql.connector.Error as e:

        print("Database Error:", e)
        return "Unable to load bug details."

    finally:

        if cursor:
            cursor.close()

        if db and db.is_connected():
            db.close()


# Logout
@app.route("/logout")
def logout():

    session.clear()
    flash("Logout successful!")
    return redirect("/login")


# Run Application
if __name__ == "__main__":

    print("\nRegistered Flask Routes:")

    for rule in app.url_map.iter_rules():
        print(rule.rule, rule.methods)

    app.run(debug=False, use_reloader=False, port=5001)
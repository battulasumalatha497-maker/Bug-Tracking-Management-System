
from flask import Flask, render_template, request, redirect, flash, session
import mysql.connector
import psycopg2
from psycopg2.extras import RealDictCursor
from werkzeug.security import generate_password_hash, check_password_hash
import os
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv(
    "SECRET_KEY",
    "development_secret_key_change_on_render"
)

DATABASE_URL = os.getenv("DATABASE_URL")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")

# PUBLIC DEMO ADMIN ACCOUNT
DEMO_ADMIN_EMAIL = "demo-admin@bugtracker-demo.com"
DEMO_ADMIN_PASSWORD = "DemoAdmin@123"
DEMO_ADMIN_NAME = "Demo Admin"


# CREATE POSTGRESQL TABLES
def create_postgres_tables(db):

    cursor = db.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            email VARCHAR(150) NOT NULL UNIQUE,
            password VARCHAR(255) NOT NULL,
            role VARCHAR(20) NOT NULL
            CHECK (role IN ('admin', 'tester', 'developer')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS bugs (
            id SERIAL PRIMARY KEY,
            title VARCHAR(200) NOT NULL,
            description TEXT NOT NULL,
            priority VARCHAR(20) DEFAULT 'Medium'
            CHECK (priority IN ('Low', 'Medium', 'High', 'Critical')),
            status VARCHAR(30) DEFAULT 'Open'
            CHECK (status IN ('Open', 'In Progress', 'Resolved', 'Closed')),
            reported_by INTEGER NOT NULL REFERENCES users(id),
            assigned_to INTEGER REFERENCES users(id),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS comments (
            id SERIAL PRIMARY KEY,
            bug_id INTEGER NOT NULL REFERENCES bugs(id),
            user_id INTEGER NOT NULL REFERENCES users(id),
            comment TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            message VARCHAR(255) NOT NULL,
            is_read BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    db.commit()
    cursor.close()


# CREATE MYSQL NOTIFICATIONS TABLE
def create_mysql_notifications_table(db):

    cursor = db.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            message VARCHAR(255) NOT NULL,
            is_read BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    db.commit()
    cursor.close()


# CREATE DEMO ADMIN AUTOMATICALLY
def create_demo_admin(db):

    cursor = None

    try:

        if DATABASE_URL:
            cursor = db.cursor()
        else:
            cursor = db.cursor()

        cursor.execute("""
            SELECT id
            FROM users
            WHERE email = %s
        """, (DEMO_ADMIN_EMAIL,))

        existing_admin = cursor.fetchone()

        if not existing_admin:

            hashed_password = generate_password_hash(
                DEMO_ADMIN_PASSWORD
            )

            cursor.execute("""
                INSERT INTO users (name, email, password, role)
                VALUES (%s, %s, %s, %s)
            """, (
                DEMO_ADMIN_NAME,
                DEMO_ADMIN_EMAIL,
                hashed_password,
                "admin"
            ))

            db.commit()

            print("Demo Admin account created successfully.")

    except Exception as e:

        db.rollback()
        print("Demo Admin Creation Error:", e)

    finally:

        if cursor:
            cursor.close()


# DATABASE CONNECTION
def get_db():

    if DATABASE_URL:

        db = psycopg2.connect(DATABASE_URL)

        try:
            create_postgres_tables(db)
            create_demo_admin(db)

        except Exception:
            db.close()
            raise

        return db

    db = mysql.connector.connect(
        host="localhost",
        user="root",
        password=MYSQL_PASSWORD,
        database="bug_tracking_db",
        port=3306
    )

    try:
        create_mysql_notifications_table(db)
        create_demo_admin(db)

    except Exception:
        db.close()
        raise

    return db


# CURSOR HELPER
def get_cursor(db, dictionary=False):

    if DATABASE_URL:

        if dictionary:
            return db.cursor(cursor_factory=RealDictCursor)

        return db.cursor()

    if dictionary:
        return db.cursor(dictionary=True)

    return db.cursor()


# CLOSE DATABASE
def close_db(db, cursor):

    if cursor:
        cursor.close()

    if db:
        db.close()


# DUPLICATE EMAIL CHECK
def duplicate_email_error(error):

    if getattr(error, "pgcode", None) == "23505":
        return True

    if getattr(error, "errno", None) == 1062:
        return True

    return False


# ADD NOTIFICATION
def add_notification(cursor, user_id, message):

    cursor.execute("""
        INSERT INTO notifications (user_id, message)
        VALUES (%s, %s)
    """, (user_id, message))


# CHECK DEMO ADMIN
def is_demo_admin():

    return session.get("demo_admin", False)


# HOME PAGE
@app.route("/")
def home():

    if "user_id" in session:

        if session.get("role") == "admin":
            return redirect("/admin-dashboard")

        return redirect("/dashboard")

    return render_template("login_selection.html")


# USER REGISTRATION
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
            cursor = get_cursor(db)

            hashed_password = generate_password_hash(password)

            cursor.execute("""
                INSERT INTO users(name, email, password, role)
                VALUES(%s, %s, %s, %s)
            """, (name, email, hashed_password, role))

            db.commit()

            flash("Registration successful! Please login.")
            return redirect("/login")

        except Exception as e:

            if db:
                db.rollback()

            print("Database Error:", e)

            if duplicate_email_error(e):
                flash("Email already registered.")
            else:
                flash("Database connection failed.")

        finally:
            close_db(db, cursor)

    return render_template("register.html")


# USER LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():

    if "user_id" in session:

        if session.get("role") == "admin":
            return redirect("/admin-dashboard")

        return redirect("/dashboard")

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = None
        cursor = None

        try:

            db = get_db()
            cursor = get_cursor(db, dictionary=True)

            cursor.execute(
                "SELECT * FROM users WHERE email=%s",
                (email,)
            )

            user = cursor.fetchone()

            if user and check_password_hash(user["password"], password):

                if user["role"] not in ["tester", "developer"]:
                    flash("This account is not a User account.")
                    return redirect("/login")

                session.clear()

                session["user_id"] = user["id"]
                session["name"] = user["name"]
                session["role"] = user["role"]

                flash("User login successful!")
                return redirect("/dashboard")

            flash("Invalid user email or password.")

        except Exception as e:

            print("Database Error:", e)
            flash("Unable to connect to database.")

        finally:
            close_db(db, cursor)

    return render_template("login.html")


# ADMIN LOGIN
@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():

    if "user_id" in session:

        if session.get("role") == "admin":
            return redirect("/admin-dashboard")

        session.clear()

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = None
        cursor = None

        try:

            db = get_db()
            cursor = get_cursor(db, dictionary=True)

            cursor.execute(
                "SELECT * FROM users WHERE email=%s AND role=%s",
                (email, "admin")
            )

            admin = cursor.fetchone()

            if admin and check_password_hash(admin["password"], password):

                session.clear()

                session["user_id"] = admin["id"]
                session["name"] = admin["name"]
                session["role"] = admin["role"]

                session["demo_admin"] = (
                    email == DEMO_ADMIN_EMAIL
                )

                flash("Admin login successful!")
                return redirect("/admin-dashboard")

            flash("Invalid Admin email or password.")

        except Exception as e:

            print("Admin Login Error:", e)
            flash("Unable to connect to database.")

        finally:
            close_db(db, cursor)

    return render_template("admin_login.html")


# USER DASHBOARD
@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        return redirect("/")

    if session.get("role") == "admin":
        return redirect("/admin-dashboard")

    return render_template(
        "dashboard.html",
        name=session["name"],
        role=session["role"]
    )


# ADMIN DASHBOARD
@app.route("/admin-dashboard")
def admin_dashboard():

    if "user_id" not in session:
        return redirect("/")

    if session.get("role") != "admin":
        flash("Access denied. Admins only.")
        return redirect("/dashboard")

    db = None
    cursor = None

    try:

        db = get_db()
        cursor = get_cursor(db, dictionary=True)

        cursor.execute("SELECT COUNT(*) AS total_users FROM users")
        total_users = cursor.fetchone()["total_users"]

        cursor.execute("SELECT COUNT(*) AS total_bugs FROM bugs")
        total_bugs = cursor.fetchone()["total_bugs"]

        cursor.execute("""
            SELECT COUNT(*) AS open_bugs
            FROM bugs WHERE status = %s
        """, ("Open",))

        open_bugs = cursor.fetchone()["open_bugs"]

        cursor.execute("""
            SELECT COUNT(*) AS resolved_bugs
            FROM bugs WHERE status = %s
        """, ("Resolved",))

        resolved_bugs = cursor.fetchone()["resolved_bugs"]

        if is_demo_admin():

            cursor.execute("""
                SELECT
                    id,
                    name,
                    'Hidden in public demo' AS email,
                    role,
                    created_at
                FROM users
                ORDER BY created_at DESC
            """)

        else:

            cursor.execute("""
                SELECT id, name, email, role, created_at
                FROM users
                ORDER BY created_at DESC
            """)

        users = cursor.fetchall()

        return render_template(
            "admin_dashboard.html",
            name=session.get("name"),
            total_users=total_users,
            total_bugs=total_bugs,
            open_bugs=open_bugs,
            resolved_bugs=resolved_bugs,
            users=users,
            demo_admin=is_demo_admin()
        )

    except Exception as e:

        if db:
            db.rollback()

        print("Admin Dashboard Error:", e)
        return "Unable to load Admin Dashboard."

    finally:
        close_db(db, cursor)


# REPORT A BUG
@app.route("/report-bug", methods=["GET", "POST"])
def report_bug():

    if "user_id" not in session:
        return redirect("/")

    if session.get("role") == "admin":
        return redirect("/admin-dashboard")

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
            cursor = get_cursor(db)

            cursor.execute("""
                INSERT INTO bugs
                (title, description, priority, reported_by)
                VALUES (%s, %s, %s, %s)
            """, (
                title,
                description,
                priority,
                session["user_id"]
            ))

            cursor.execute("""
                SELECT id FROM users WHERE role = %s
            """, ("admin",))

            admins = cursor.fetchall()

            for admin in admins:
                add_notification(
                    cursor,
                    admin[0],
                    "New bug reported: " + title
                )

            db.commit()

            flash("Bug reported successfully!")
            return redirect("/dashboard")

        except Exception as e:

            if db:
                db.rollback()

            print("Database Error:", e)
            flash("Unable to save bug.")

        finally:
            close_db(db, cursor)

    return render_template("report_bug.html")


# ALL BUGS - SEARCH AND FILTER
@app.route("/all-bugs")
def all_bugs():

    if "user_id" not in session:
        return redirect("/")

    db = None
    cursor = None

    try:

        db = get_db()
        cursor = get_cursor(db, dictionary=True)

        search_query = request.args.get("q", "").strip()
        priority = request.args.get("priority", "").strip()
        status = request.args.get("status", "").strip()

        query = """
            SELECT id, title, description, priority, status
            FROM bugs
            WHERE 1=1
        """

        params = []

        if search_query:

            query += """
                AND (
                    LOWER(title) LIKE LOWER(%s)
                    OR LOWER(description) LIKE LOWER(%s)
                )
            """

            search_value = "%" + search_query + "%"
            params.extend([search_value, search_value])

        if priority in ["Low", "Medium", "High", "Critical"]:
            query += " AND priority = %s"
            params.append(priority)

        if status in ["Open", "In Progress", "Resolved", "Closed"]:
            query += " AND status = %s"
            params.append(status)

        query += " ORDER BY created_at DESC"

        cursor.execute(query, tuple(params))
        bugs = cursor.fetchall()

        return render_template(
            "all_bugs.html",
            bugs=bugs
        )

    except Exception as e:

        print("Database Error:", e)
        return "Unable to load bugs."

    finally:
        close_db(db, cursor)


# ASSIGN BUGS
@app.route("/assign-bugs", methods=["GET", "POST"])
def assign_bugs():

    if "user_id" not in session:
        return redirect("/")

    if session.get("role") != "tester":
        return "Only testers can assign bugs."

    db = None
    cursor = None

    try:

        db = get_db()
        cursor = get_cursor(db, dictionary=True)

        if request.method == "POST":

            bug_id = request.form.get("bug_id")
            developer_id = request.form.get("developer_id")

            if not bug_id or not developer_id:
                flash("Please select a bug and developer.")

            else:

                cursor.execute("""
                    SELECT id, title FROM bugs WHERE id = %s
                """, (bug_id,))

                bug = cursor.fetchone()

                cursor.execute("""
                    SELECT id FROM users
                    WHERE id = %s AND role = 'developer'
                """, (developer_id,))

                developer = cursor.fetchone()

                if not bug:
                    flash("Bug not found.")

                elif not developer:
                    flash("Invalid developer selected.")

                else:

                    cursor.execute("""
                        UPDATE bugs
                        SET assigned_to = %s
                        WHERE id = %s
                    """, (developer_id, bug_id))

                    add_notification(
                        cursor,
                        developer["id"],
                        "A bug has been assigned to you: " + bug["title"]
                    )

                    db.commit()
                    flash("Bug successfully assigned!")

        cursor.execute("""
            SELECT id, title, status
            FROM bugs
            ORDER BY created_at DESC
        """)

        bugs = cursor.fetchall()

        cursor.execute("""
            SELECT id, name
            FROM users
            WHERE role = 'developer'
            ORDER BY name
        """)

        developers = cursor.fetchall()

        return render_template(
            "assign_bugs.html",
            bugs=bugs,
            developers=developers
        )

    except Exception as e:

        if db:
            db.rollback()

        print("Database Error:", e)
        return "Unable to assign bug."

    finally:
        close_db(db, cursor)


# UPDATE BUG STATUS
@app.route("/update-status", methods=["GET", "POST"])
def update_status():

    if "user_id" not in session:
        return redirect("/")

    if is_demo_admin():
        return "Demo Admin has read-only access."

    db = None
    cursor = None

    try:

        db = get_db()
        cursor = get_cursor(db, dictionary=True)

        if request.method == "POST":

            bug_id = request.form.get("bug_id")
            status = request.form.get("status")

            allowed_status = [
                "Open", "In Progress", "Resolved", "Closed"
            ]

            if status not in allowed_status:
                flash("Invalid status selected.")
                return redirect("/update-status")

            cursor.execute("""
                SELECT title, reported_by
                FROM bugs
                WHERE id = %s
            """, (bug_id,))

            bug = cursor.fetchone()

            if not bug:
                flash("Bug not found.")
                return redirect("/update-status")

            cursor.execute("""
                UPDATE bugs
                SET status = %s
                WHERE id = %s
            """, (status, bug_id))

            add_notification(
                cursor,
                bug["reported_by"],
                "Status updated for bug '" + bug["title"] + "': " + status
            )

            db.commit()

            flash("Bug status updated successfully!")
            return redirect("/all-bugs")

        cursor.execute("""
            SELECT id, title, status
            FROM bugs ORDER BY id DESC
        """)

        bugs = cursor.fetchall()

        return render_template("update_status.html", bugs=bugs)

    except Exception as e:

        if db:
            db.rollback()

        print("Update Status Error:", e)
        flash("Something went wrong.")
        return redirect("/dashboard")

    finally:
        close_db(db, cursor)


# BUG DETAILS AND COMMENTS
@app.route("/bug-details", methods=["GET", "POST"])
def bug_details():

    if "user_id" not in session:
        return redirect("/")

    db = None
    cursor = None

    try:

        db = get_db()
        cursor = get_cursor(db, dictionary=True)

        bug_id = request.args.get("bug_id")

        if request.method == "POST":

            action = request.form.get("action")

            if action == "add_comment":

                if is_demo_admin():
                    return "Demo Admin has read-only access."

                bug_id = request.form.get("bug_id")
                comment = request.form.get("comment", "").strip()

                if not bug_id or not comment:
                    flash("Please enter a comment.")
                    return redirect("/bug-details")

                cursor.execute("""
                    INSERT INTO comments (bug_id, user_id, comment)
                    VALUES (%s, %s, %s)
                """, (bug_id, session["user_id"], comment))

                db.commit()

                flash("Comment added successfully!")

                return redirect(
                    "/bug-details?bug_id=" + str(bug_id)
                )

            else:
                bug_id = request.form.get("bug_id")

        cursor.execute("""
            SELECT id, title
            FROM bugs ORDER BY id DESC
        """)

        bugs = cursor.fetchall()

        selected_bug = None
        comments = []

        if bug_id:

            cursor.execute("""
                SELECT
                    bugs.id,
                    bugs.title,
                    bugs.description,
                    bugs.priority,
                    bugs.status,
                    bugs.created_at,
                    reporter.name AS reporter_name,
                    developer.name AS developer_name
                FROM bugs
                JOIN users AS reporter
                    ON bugs.reported_by = reporter.id
                LEFT JOIN users AS developer
                    ON bugs.assigned_to = developer.id
                WHERE bugs.id = %s
            """, (bug_id,))

            selected_bug = cursor.fetchone()

            if selected_bug:

                cursor.execute("""
                    SELECT
                        comments.comment,
                        comments.created_at,
                        users.name AS user_name
                    FROM comments
                    JOIN users
                        ON comments.user_id = users.id
                    WHERE comments.bug_id = %s
                    ORDER BY comments.created_at DESC
                """, (bug_id,))

                comments = cursor.fetchall()

        return render_template(
            "bug_details.html",
            bugs=bugs,
            selected_bug=selected_bug,
            comments=comments,
            demo_admin=is_demo_admin()
        )

    except Exception as e:

        if db:
            db.rollback()

        print("Bug Details Error:", e)
        flash("Unable to load bug details.")
        return redirect("/dashboard")

    finally:
        close_db(db, cursor)


# NOTIFICATIONS PAGE
@app.route("/notifications")
def notifications():

    if "user_id" not in session:
        return redirect("/")

    db = None
    cursor = None

    try:

        db = get_db()
        cursor = get_cursor(db, dictionary=True)

        cursor.execute("""
            SELECT id, message, is_read, created_at
            FROM notifications
            WHERE user_id = %s
            ORDER BY created_at DESC
        """, (session["user_id"],))

        user_notifications = cursor.fetchall()

        cursor.execute("""
            SELECT COUNT(*) AS unread_count
            FROM notifications
            WHERE user_id = %s AND is_read = FALSE
        """, (session["user_id"],))

        unread_count = cursor.fetchone()["unread_count"]

        return render_template(
            "notifications.html",
            notifications=user_notifications,
            unread_count=unread_count
        )

    except Exception as e:

        print("Notifications Error:", e)
        return "Unable to load notifications."

    finally:
        close_db(db, cursor)


# MARK NOTIFICATION AS READ
@app.route(
    "/mark-notification-read/<int:notification_id>",
    methods=["POST"]
)
def mark_notification_read(notification_id):

    if "user_id" not in session:
        return redirect("/")

    if is_demo_admin():
        return "Demo Admin has read-only access."

    db = None
    cursor = None

    try:

        db = get_db()
        cursor = get_cursor(db)

        cursor.execute("""
            UPDATE notifications
            SET is_read = TRUE
            WHERE id = %s AND user_id = %s
        """, (notification_id, session["user_id"]))

        db.commit()
        flash("Notification marked as read.")

    except Exception as e:

        if db:
            db.rollback()

        print("Mark Notification Error:", e)
        flash("Unable to update notification.")

    finally:
        close_db(db, cursor)

    return redirect("/notifications")


# USER PROFILE
@app.route("/profile")
def profile():

    if "user_id" not in session:
        return redirect("/")

    db = None
    cursor = None

    try:

        db = get_db()
        cursor = get_cursor(db, dictionary=True)

        cursor.execute("""
            SELECT id, name, email, role
            FROM users
            WHERE id = %s
        """, (session["user_id"],))

        user = cursor.fetchone()

        if not user:
            session.clear()
            return redirect("/")

        if is_demo_admin():
            user["email"] = "Hidden in public demo"

        return render_template("profile.html", user=user)

    except Exception as e:

        print("Profile Error:", e)
        flash("Unable to load profile.")
        return redirect("/admin-dashboard")

    finally:
        close_db(db, cursor)


# CHANGE PASSWORD
@app.route("/change-password", methods=["GET", "POST"])
def change_password():

    if "user_id" not in session:
        return redirect("/")

    if is_demo_admin():
        return "Demo Admin password cannot be changed."

    db = None
    cursor = None

    try:

        if request.method == "POST":

            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            confirm_password = request.form.get("confirm_password", "")

            if not current_password or not new_password or not confirm_password:
                flash("Please fill all password fields.")
                return redirect("/change-password")

            if len(new_password) < 8:
                flash("New password must contain at least 8 characters.")
                return redirect("/change-password")

            if new_password != confirm_password:
                flash("New passwords do not match.")
                return redirect("/change-password")

            if current_password == new_password:
                flash("New password must be different from current password.")
                return redirect("/change-password")

            db = get_db()
            cursor = get_cursor(db, dictionary=True)

            cursor.execute("""
                SELECT password
                FROM users
                WHERE id = %s
            """, (session["user_id"],))

            user = cursor.fetchone()

            if not user or not check_password_hash(
                user["password"], current_password
            ):
                flash("Current password is incorrect.")
                return redirect("/change-password")

            hashed_password = generate_password_hash(new_password)

            cursor.execute("""
                UPDATE users
                SET password = %s
                WHERE id = %s
            """, (hashed_password, session["user_id"]))

            db.commit()

            flash("Password changed successfully!")
            return redirect("/dashboard")

        return render_template("change_password.html")

    except Exception as e:

        if db:
            db.rollback()

        print("Change Password Error:", e)
        flash("Unable to change password.")
        return redirect("/dashboard")

    finally:
        close_db(db, cursor)


# LOGOUT
@app.route("/logout")
def logout():

    session.clear()
    flash("Logout successful!")

    return redirect("/")


# RUN APPLICATION
if __name__ == "__main__":

    print("\nRegistered Flask Routes:")

    for rule in app.url_map.iter_rules():
        print(rule.rule, rule.methods)

    port = int(os.environ.get("PORT", 5001))

    app.run(
        debug=False,
        use_reloader=False,
        port=port
    )

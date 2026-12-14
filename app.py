"""Flask Web UI - uses services.py for all wallet operations."""
import io
from functools import wraps
from flask import Flask, Response, flash, redirect, render_template, request, session, url_for
from database import init_db
import services as sv

app = Flask(__name__)
app.secret_key = "wallet-secret-key"


def login_required(f):
    @wraps(f)
    def w(*args, **kwargs):
        return f(*args, **kwargs) if "user_id" in session else redirect(url_for("login"))
    return w


def admin_required(f):
    @wraps(f)
    def w(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Admin access only.", "error")
            return redirect(url_for("dashboard" if "user_id" in session else "login"))
        return f(*args, **kwargs)
    return w


@app.route("/")
def index():
    return redirect(url_for("dashboard" if "user_id" in session else "login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        try:
            sv.register(f.get("full_name", ""), f.get("username", ""), f.get("phone", ""),
                        f.get("email", ""), f.get("password", ""), f.get("device", ""),
                        f.get("nid_number", ""))
            flash("Registration successful! Please log in.", "success")
            return redirect(url_for("login"))
        except sv.WalletError as e:
            flash(str(e), "error")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = sv.authenticate(request.form.get("username", ""), request.form.get("password", ""))
        if u:
            session.update(user_id=u["id"], username=u["username"], role=u["role"], full_name=u["full_name"])
            return redirect(url_for("admin_dashboard" if u["role"] == "admin" else "dashboard"))
        flash("Wrong username or password.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    if session["role"] == "admin":
        return redirect(url_for("admin_dashboard"))
    uid = session["user_id"]
    return render_template("dashboard.html", user={"full_name": session["full_name"]},
                           balance=sv.get_balance(uid), txs=sv.fetch_transactions(uid, limit=10))


@app.route("/deposit", methods=["POST"])
@login_required
def deposit():
    try:
        amount = float(request.form.get("amount", 0))
        trx_id = sv.deposit(session["user_id"], amount)
        flash(f"{amount:,.2f} Tk added to your wallet (Trx ID: {trx_id}).", "success")
    except (ValueError, sv.WalletError) as e:
        flash(str(e) if isinstance(e, sv.WalletError) else "Enter a valid amount.", "error")
    return redirect(url_for("dashboard"))


@app.route("/send", methods=["GET", "POST"])
@login_required
def send():
    if session["role"] == "admin":
        return redirect(url_for("admin_dashboard"))
    uid = session["user_id"]
    if request.method == "POST":
        f = request.form
        try:
            amt = float(f.get("amount", 0))
            lvl, sc, trx_id = sv.send_money(
                uid, f.get("receiver", ""), amt, f.get("device", ""), f.get("note", ""),
                location=f.get("location", "Dhaka")
            )
            if lvl == "HIGH":
                flash(f"High risk (Score {sc}). Transaction held for Admin review. Trx ID: {trx_id}", "error")
            elif lvl == "MEDIUM":
                flash(f"Transaction completed, but fraud alert created (Score {sc}). Trx ID: {trx_id}", "warning")
            else:
                flash(f"Transaction successful. Trx ID: {trx_id}", "success")
            return redirect(url_for("dashboard"))
        except (ValueError, sv.WalletError) as e:
            flash(str(e) if isinstance(e, sv.WalletError) else "Enter a valid amount.", "error")
    return render_template("send.html", devices=sv.get_devices(uid), balance=sv.get_balance(uid))


@app.route("/transactions")
@login_required
def transactions():
    r, s = request.args.get("risk") or None, request.args.get("status") or None
    uid = None if session["role"] == "admin" else session["user_id"]
    return render_template("transactions.html", txs=sv.fetch_transactions(uid, r, s), risk=r, status=s)


@app.route("/export/transactions.csv")
@login_required
def export_csv():
    r, s = request.args.get("risk") or None, request.args.get("status") or None
    uid = None if session["role"] == "admin" else session["user_id"]
    out = io.StringIO()
    sv.export_csv(out, sv.fetch_transactions(uid, r, s))
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=transactions.csv"})


@app.route("/admin")
@admin_required
def admin_dashboard():
    return render_template("admin.html", stats=sv.admin_stats(), alerts=sv.fetch_alerts())


@app.route("/admin/customers")
@admin_required
def customers():
    return render_template("customers.html", rows=sv.fetch_customers())


@app.route("/admin/alert/<int:alert_id>/<action>", methods=["POST"])
@admin_required
def alert_action(alert_id, action):
    try:
        msg = sv.review_alert(alert_id, action, admin_id=session["user_id"])
        flash(msg, "success")
    except sv.WalletError as e:
        flash(str(e), "error")
    return redirect(url_for("admin_dashboard"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)

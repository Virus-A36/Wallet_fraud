"""Wallet business logic & database operations with extended attributes."""
import csv
from decimal import Decimal
import random
import string

from database import IntegrityError, get_db, now
from fraud import check_fraud
from security import check_password_hash, generate_password_hash


class WalletError(Exception):
    """Validation / business error shown to the user."""


def _gen_trx_id():
    chars = string.ascii_uppercase + string.digits
    return "TRX" + "".join(random.choices(chars, k=9))


def _query(sql, params=()):
    conn = get_db()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


# ---------- auth ----------
def authenticate(username, password):
    rows = _query("SELECT * FROM users WHERE username=?", (username.strip().lower(),))
    if rows and check_password_hash(rows[0]["password_hash"], password):
        return dict(rows[0])
    return None


def register(full_name, username, phone, email, password, device="Phone-1", nid_number=""):
    full_name, username = full_name.strip(), username.strip().lower()
    phone, email = phone.strip(), email.strip()
    device = device.strip() or "Phone-1"
    nid_number = nid_number.strip() or f"1990{random.randint(100000, 999999)}"

    if not (full_name and username and phone and password):
        raise WalletError("Please fill in all required fields.")
    if len(password) < 6:
        raise WalletError("Password must be at least 6 characters.")

    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO users(username,password_hash,role,full_name,phone,email,nid_number,account_status,created_at) "
            "VALUES(?,?,'customer',?,?,?,?, 'ACTIVE',?)",
            (username, generate_password_hash(password), full_name, phone, email, nid_number, now())
        )
        user_id = cur.lastrowid
        conn.execute("INSERT INTO wallets(user_id,balance,daily_limit,daily_spent,status,updated_at) VALUES(?,0,100000,0,'ACTIVE',?)",
                     (user_id, now()))
        conn.execute("INSERT INTO devices(user_id,device_name,device_type,ip_address,location,is_trusted,last_used_at) VALUES(?,?,'Mobile','127.0.0.1','Dhaka',1,?)",
                     (user_id, device, now()))
        conn.commit()
    except IntegrityError:
        raise WalletError("This username, phone number, or NID already exists.")
    finally:
        conn.close()


# ---------- wallet ----------
def get_balance(user_id, conn=None):
    c = conn or get_db()
    try:
        row = c.execute("SELECT balance FROM wallets WHERE user_id=?", (user_id,)).fetchone()
        return row["balance"] if row else 0
    finally:
        if not conn:
            c.close()


def get_devices(user_id):
    return [r["device_name"] for r in _query("SELECT device_name FROM devices WHERE user_id=?", (user_id,))]


def deposit(user_id, amount):
    if amount <= 0 or amount > 500000:
        raise WalletError("Enter a valid amount (maximum 500,000 Tk).")
    conn = get_db()
    try:
        conn.execute("UPDATE wallets SET balance = balance + ?, updated_at = ? WHERE user_id=?", (amount, now(), user_id))
        trx_id = _gen_trx_id()
        conn.execute(
            "INSERT INTO transactions(trx_id,sender_id,receiver_id,amount,fee,type,device,ip_address,location,status,risk_score,risk_level,created_at) "
            "VALUES(?,NULL,?,?,0,'DEPOSIT','Web/App','127.0.0.1','Dhaka','COMPLETED',0,'LOW',?)",
            (trx_id, user_id, amount, now())
        )
        conn.commit()
        return trx_id
    finally:
        conn.close()


def send_money(user_id, receiver_name, amount, device, note="", ip_address="127.0.0.1", location="Dhaka"):
    """Validates transfer, checks fraud rules, and moves money or holds for admin review."""
    receiver_name = receiver_name.strip().lower()
    device = device.strip() or "Phone-1"
    location = location.strip() or "Dhaka"

    conn = get_db()
    try:
        sender_user = conn.execute("SELECT account_status FROM users WHERE id=?", (user_id,)).fetchone()
        if sender_user and sender_user["account_status"] != "ACTIVE":
            raise WalletError("Your account is suspended or blocked. Cannot send money.")

        sender_wallet = conn.execute("SELECT balance, status, daily_limit, daily_spent FROM wallets WHERE user_id=?", (user_id,)).fetchone()
        if not sender_wallet:
            raise WalletError("Sender wallet not found.")
        if sender_wallet["status"] != "ACTIVE":
            raise WalletError("Your wallet is frozen. Contact administrator.")

        receiver = conn.execute("SELECT id, account_status FROM users WHERE username=? AND role='customer'", (receiver_name,)).fetchone()
        if amount <= 0:
            raise WalletError("Enter a valid amount.")
        if not receiver:
            raise WalletError("Receiver (username) not found.")
        if receiver["id"] == user_id:
            raise WalletError("You cannot send money to your own wallet.")
        if receiver["account_status"] != "ACTIVE":
            raise WalletError("Receiver's account is currently inactive.")

        fee = 5.00 if amount >= 500 else 0.00
        total_deduction = amount + fee

        if Decimal(str(total_deduction)) > Decimal(str(sender_wallet["balance"])):
            raise WalletError(f"Insufficient balance. Total required: {total_deduction:,.2f} Tk (including {fee:,.2f} Tk fee).")

        score, level, reasons, alert_type = check_fraud(conn, user_id, amount, device, location)
        status = "HELD" if level == "HIGH" else "COMPLETED"
        trx_id = _gen_trx_id()

        cur = conn.execute(
            "INSERT INTO transactions(trx_id,sender_id,receiver_id,amount,fee,type,device,ip_address,location,note,status,risk_score,risk_level,created_at) "
            "VALUES(?,?,?,?,?,'SEND',?,?,?,?,?,?,?,?)",
            (trx_id, user_id, receiver["id"], amount, fee, device, ip_address, location, note, status, score, level, now())
        )
        tx_id = cur.lastrowid

        if level != "LOW":
            conn.execute(
                "INSERT INTO fraud_alerts(transaction_id,user_id,alert_type,risk_score,risk_level,reasons,status,created_at) "
                "VALUES(?,?,?,?,?,?,'PENDING',?)",
                (tx_id, user_id, alert_type, score, level, " | ".join(reasons), now())
            )

        if status == "COMPLETED":
            conn.execute("UPDATE wallets SET balance = balance - ?, daily_spent = daily_spent + ?, updated_at = ? WHERE user_id=?",
                         (total_deduction, amount, now(), user_id))
            conn.execute("UPDATE wallets SET balance = balance + ?, updated_at = ? WHERE user_id=?",
                         (amount, now(), receiver["id"]))
            conn.execute("INSERT IGNORE INTO devices(user_id,device_name,device_type,ip_address,location,is_trusted,last_used_at) "
                         "VALUES(?,?,'Mobile',?,?,1,?)",
                         (user_id, device, ip_address, location, now()))

        conn.commit()
        return level, score, trx_id
    finally:
        conn.close()


# ---------- reports & admin ----------
def fetch_transactions(user_id=None, risk=None, status=None, limit=None):
    sql = """SELECT t.id, t.trx_id, t.created_at, t.type, s.username AS sender, r.username AS receiver,
                    t.amount, t.fee, t.device, t.location, t.status, t.risk_score, t.risk_level
             FROM transactions t
             LEFT JOIN users s ON s.id = t.sender_id
             LEFT JOIN users r ON r.id = t.receiver_id WHERE 1=1"""
    params = []
    if user_id:
        sql += " AND (t.sender_id=? OR (t.receiver_id=? AND t.status='COMPLETED'))"
        params += [user_id, user_id]
    if risk:
        sql += " AND t.risk_level=?"
        params.append(risk)
    if status:
        sql += " AND t.status=?"
        params.append(status)
    sql += " ORDER BY t.id DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return _query(sql, params)


def export_csv(target, rows):
    def _write(f):
        w = csv.writer(f)
        w.writerow(["ID", "Trx ID", "Date", "Type", "Sender", "Receiver", "Amount (Tk)", "Fee (Tk)", "Device", "Location", "Status", "Risk Score", "Risk Level"])
        for t in rows:
            w.writerow([t["id"], t["trx_id"] or "-", t["created_at"], t["type"], t["sender"] or "-", t["receiver"] or "-",
                        t["amount"], t["fee"], t["device"] or "-", t["location"] or "-", t["status"], t["risk_score"], t["risk_level"]])

    if isinstance(target, str):
        with open(target, "w", newline="", encoding="utf-8-sig") as f:
            _write(f)
    else:
        _write(target)


def admin_stats():
    conn = get_db()
    try:
        q = lambda s: conn.execute(s).fetchone()[0]
        c_count = q("SELECT COUNT(*) FROM users WHERE role='customer'")
        tx_count = q("SELECT COUNT(*) FROM transactions")
        return {
            "customers": c_count,
            "users": c_count,
            "transactions": tx_count,
            "txs": tx_count,
            "volume": q("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE status='COMPLETED'"),
            "pending": q("SELECT COUNT(*) FROM fraud_alerts WHERE status='PENDING'"),
            "high": q("SELECT COUNT(*) FROM fraud_alerts WHERE risk_level='HIGH'"),
        }
    finally:
        conn.close()


def fetch_alerts():
    return _query("""SELECT a.id, a.created_at, u.username, t.trx_id, t.amount, t.fee, t.device, t.location,
                            a.alert_type, a.risk_score, a.risk_level, a.reasons, a.status, a.admin_notes, t.status AS tx_status
                     FROM fraud_alerts a
                     JOIN users u ON u.id = a.user_id
                     JOIN transactions t ON t.id = a.transaction_id
                     ORDER BY (a.status='PENDING') DESC, a.id DESC LIMIT 100""")


def fetch_customers():
    return _query("""SELECT u.id, u.username, u.full_name, u.phone, u.email, u.nid_number, u.account_status,
                            w.balance, w.daily_limit, w.daily_spent, w.status AS wallet_status, u.created_at
                     FROM users u LEFT JOIN wallets w ON w.user_id = u.id
                     WHERE u.role='customer' ORDER BY u.id""")


def review_alert(alert_id, action, admin_id=1, admin_notes=""):
    """Reviews an alert: action is 'approve' or 'reject'."""
    if action not in ("approve", "reject"):
        raise WalletError("Unknown action.")
    conn = get_db()
    try:
        alert = conn.execute("SELECT * FROM fraud_alerts WHERE id=?", (alert_id,)).fetchone()
        if not alert or alert["status"] != "PENDING":
            raise WalletError("This alert has already been reviewed.")
        tx = conn.execute("SELECT * FROM transactions WHERE id=?", (alert["transaction_id"],)).fetchone()

        notes = admin_notes.strip() or f"Reviewed by Admin #{admin_id} ({action.upper()})"

        if tx["status"] == "HELD":
            total_deduction = tx["amount"] + (tx["fee"] or 0)
            if action == "approve":
                if get_balance(tx["sender_id"], conn) >= total_deduction:
                    conn.execute("UPDATE wallets SET balance = balance - ?, daily_spent = daily_spent + ?, updated_at = ? WHERE user_id=?",
                                 (total_deduction, tx["amount"], now(), tx["sender_id"]))
                    conn.execute("UPDATE wallets SET balance = balance + ?, updated_at = ? WHERE user_id=?",
                                 (tx["amount"], now(), tx["receiver_id"]))
                    conn.execute("UPDATE transactions SET status='COMPLETED' WHERE id=?", (tx["id"],))
                    conn.execute("INSERT IGNORE INTO devices(user_id,device_name,device_type,ip_address,location,is_trusted,last_used_at) "
                                 "VALUES(?,?,'Mobile',?,?,1,?)",
                                 (tx["sender_id"], tx["device"], tx["ip_address"] or "127.0.0.1", tx["location"] or "Dhaka", now()))
                    conn.execute("UPDATE fraud_alerts SET status='APPROVED', reviewed_by=?, reviewed_at=?, admin_notes=? WHERE id=?",
                                 (admin_id, now(), notes, alert_id))
                    msg = "Transaction approved and funds transferred."
                else:
                    conn.execute("UPDATE transactions SET status='CANCELLED' WHERE id=?", (tx["id"],))
                    conn.execute("UPDATE fraud_alerts SET status='REJECTED', reviewed_by=?, reviewed_at=?, admin_notes=? WHERE id=?",
                                 (admin_id, now(), "Cancelled due to insufficient balance", alert_id))
                    msg = "Transaction cancelled because of insufficient balance."
            else:
                conn.execute("UPDATE transactions SET status='CANCELLED' WHERE id=?", (tx["id"],))
                conn.execute("UPDATE fraud_alerts SET status='REJECTED', reviewed_by=?, reviewed_at=?, admin_notes=? WHERE id=?",
                             (admin_id, now(), notes, alert_id))
                msg = "Transaction rejected by admin."
        else:
            new_status = "SAFE" if action == "approve" else "FRAUD"
            conn.execute("UPDATE fraud_alerts SET status=?, reviewed_by=?, reviewed_at=?, admin_notes=? WHERE id=?",
                         (new_status, admin_id, now(), notes, alert_id))
            if action == "reject":
                conn.execute("UPDATE transactions SET status='FRAUD' WHERE id=?", (tx["id"],))
            msg = f"Transaction marked as {new_status}."

        conn.commit()
        return msg
    finally:
        conn.close()

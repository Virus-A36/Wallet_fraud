"""Database connection & initialization for MySQL (XAMPP compatible)."""
import os
from datetime import datetime
import pymysql
from pymysql.err import IntegrityError

HOST = os.environ.get("MYSQL_HOST", "localhost")
PORT = int(os.environ.get("MYSQL_PORT", 3306))
USER = os.environ.get("MYSQL_USER", "root")
PASSWORD = os.environ.get("MYSQL_PASSWORD", "")
DB_NAME = os.environ.get("MYSQL_DB", "wallet_fraud_db")


class Row(dict):
    """Allows accessing columns by key ('id') or numeric index (0)."""
    def __getitem__(self, k):
        return list(self.values())[k] if isinstance(k, int) else super().__getitem__(k)


class AppCursor(pymysql.cursors.DictCursor):
    dict_type = Row


class AppConn(pymysql.connections.Connection):
    """Connection with .execute() helper supporting '?' and 'INSERT OR IGNORE'."""
    def execute(self, sql, params=None):
        cur = self.cursor()
        sql = sql.replace("INSERT OR IGNORE", "INSERT IGNORE").replace("?", "%s")
        cur.execute(sql, params or ())
        return cur


def get_db():
    return AppConn(host=HOST, port=PORT, user=USER, password=PASSWORD,
                   database=DB_NAME, cursorclass=AppCursor, charset="utf8mb4")


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def init_db():
    """Creates database and tables if they do not exist, runs migrations, and seeds initial admin."""
    root = pymysql.connect(host=HOST, port=PORT, user=USER, password=PASSWORD, charset="utf8mb4")
    root.cursor().execute(f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}` CHARACTER SET utf8mb4")
    root.close()

    conn = get_db()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY, username VARCHAR(100) UNIQUE NOT NULL,
        password_hash VARCHAR(255) NOT NULL, role VARCHAR(50) NOT NULL DEFAULT 'customer',
        full_name VARCHAR(150) NOT NULL, phone VARCHAR(50) UNIQUE, email VARCHAR(150),
        nid_number VARCHAR(30) NULL, account_status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
        created_at VARCHAR(50)
    );""")
    cur.execute("""CREATE TABLE IF NOT EXISTS wallets (
        user_id INT PRIMARY KEY, balance DECIMAL(15,2) NOT NULL DEFAULT 0,
        daily_limit DECIMAL(15,2) NOT NULL DEFAULT 100000.00,
        daily_spent DECIMAL(15,2) NOT NULL DEFAULT 0.00,
        status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE', updated_at VARCHAR(50),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );""")
    cur.execute("""CREATE TABLE IF NOT EXISTS devices (
        id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL, device_name VARCHAR(100) NOT NULL,
        device_type VARCHAR(50) NOT NULL DEFAULT 'Mobile', ip_address VARCHAR(50) DEFAULT '127.0.0.1',
        location VARCHAR(100) DEFAULT 'Dhaka', is_trusted TINYINT(1) DEFAULT 1, last_used_at VARCHAR(50),
        UNIQUE KEY uk_user_device (user_id, device_name), FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );""")
    cur.execute("""CREATE TABLE IF NOT EXISTS transactions (
        id INT AUTO_INCREMENT PRIMARY KEY, trx_id VARCHAR(30) UNIQUE,
        sender_id INT, receiver_id INT, amount DECIMAL(15,2) NOT NULL,
        fee DECIMAL(10,2) NOT NULL DEFAULT 0.00, type VARCHAR(20) NOT NULL,
        device VARCHAR(100), ip_address VARCHAR(50) DEFAULT '127.0.0.1', location VARCHAR(100) DEFAULT 'Dhaka',
        note TEXT, status VARCHAR(30) NOT NULL, risk_score INT DEFAULT 0, risk_level VARCHAR(20) DEFAULT 'LOW',
        created_at VARCHAR(50), INDEX (sender_id, created_at)
    );""")
    cur.execute("""CREATE TABLE IF NOT EXISTS fraud_alerts (
        id INT AUTO_INCREMENT PRIMARY KEY, transaction_id INT NOT NULL, user_id INT NOT NULL,
        alert_type VARCHAR(50) NOT NULL DEFAULT 'SUSPICIOUS_TX', risk_score INT, risk_level VARCHAR(20),
        reasons TEXT, status VARCHAR(30) NOT NULL DEFAULT 'PENDING',
        reviewed_by INT, reviewed_at VARCHAR(50), admin_notes TEXT,
        created_at VARCHAR(50), INDEX (status)
    );""")

    # Auto-migration for existing tables if columns are missing
    migrations = [
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS nid_number VARCHAR(30) NULL",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS account_status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'",
        "ALTER TABLE wallets ADD COLUMN IF NOT EXISTS daily_limit DECIMAL(15,2) NOT NULL DEFAULT 100000.00",
        "ALTER TABLE wallets ADD COLUMN IF NOT EXISTS daily_spent DECIMAL(15,2) NOT NULL DEFAULT 0.00",
        "ALTER TABLE wallets ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'",
        "ALTER TABLE wallets ADD COLUMN IF NOT EXISTS updated_at VARCHAR(50) NULL",
        "ALTER TABLE devices ADD COLUMN IF NOT EXISTS device_type VARCHAR(50) NOT NULL DEFAULT 'Mobile'",
        "ALTER TABLE devices ADD COLUMN IF NOT EXISTS ip_address VARCHAR(50) NULL DEFAULT '127.0.0.1'",
        "ALTER TABLE devices ADD COLUMN IF NOT EXISTS location VARCHAR(100) NULL DEFAULT 'Dhaka'",
        "ALTER TABLE devices ADD COLUMN IF NOT EXISTS is_trusted TINYINT(1) NOT NULL DEFAULT 1",
        "ALTER TABLE devices ADD COLUMN IF NOT EXISTS last_used_at VARCHAR(50) NULL",
        "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS trx_id VARCHAR(30) NULL",
        "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS fee DECIMAL(10,2) NOT NULL DEFAULT 0.00",
        "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS ip_address VARCHAR(50) NULL DEFAULT '127.0.0.1'",
        "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS location VARCHAR(100) NULL DEFAULT 'Dhaka'",
        "ALTER TABLE fraud_alerts ADD COLUMN IF NOT EXISTS alert_type VARCHAR(50) NOT NULL DEFAULT 'SUSPICIOUS_TX'",
        "ALTER TABLE fraud_alerts ADD COLUMN IF NOT EXISTS reviewed_by INT NULL",
        "ALTER TABLE fraud_alerts ADD COLUMN IF NOT EXISTS reviewed_at VARCHAR(50) NULL",
        "ALTER TABLE fraud_alerts ADD COLUMN IF NOT EXISTS admin_notes TEXT NULL"
    ]
    for m in migrations:
        try:
            cur.execute(m)
        except Exception:
            pass

    if not conn.execute("SELECT id FROM users WHERE username='admin'").fetchone():
        admin_hash = "pbkdf2_sha256$200000$6e0b553daaf59f871d816ed589be5fcd$9269d65407fa38ed15d91748ae4c22e04fe068c2b66b2ad5782bdf7ce053586f"
        cur = conn.execute("INSERT INTO users(username,password_hash,role,full_name,phone,email,nid_number,account_status,created_at) VALUES(?,?,'admin','Admin','01700000000','admin@example.com','1000000000','ACTIVE',?)",
                           ("admin", admin_hash, now()))
        conn.execute("INSERT INTO wallets(user_id,balance,daily_limit,daily_spent,status,updated_at) VALUES(?,0,1000000,0,'ACTIVE',?)", (cur.lastrowid, now()))
        conn.execute("INSERT IGNORE INTO devices(user_id,device_name,device_type,ip_address,location,is_trusted,last_used_at) VALUES(?,'Admin-Device','Desktop','127.0.0.1','Dhaka',1,?)", (cur.lastrowid, now()))
    conn.commit()
    conn.close()

# Mobile Wallet Fraud Detection System

A **desktop application** built with Python (Tkinter) and **MySQL** (XAMPP / MariaDB compatible).
(Optional Flask web version is also included as `app.py`.)

## Prerequisites
1. **XAMPP MySQL** (or standard MySQL server) running on port `3306`.
2. Install Python dependencies:
```bash
py -m pip install -r requirements.txt
```

## How to run
```bash
py desktop_app.py
```
* The database `wallet_fraud_db` and all tables (`users`, `wallets`, `devices`, `transactions`, `fraud_alerts`) are created and auto-migrated automatically on launch.
* (Optional web version: `py app.py`, then open `http://127.0.0.1:5000` in your browser).

## MySQL Configuration ([database.py](file:///c:/Users/Hp/Downloads/wallet_fraud_project/wallet_fraud_project/database.py))
Default settings work automatically with XAMPP:
* **Host**: `localhost`
* **Port**: `3306`
* **User**: `root`
* **Password**: `""` (empty)
* **Database**: `wallet_fraud_db`

## Login & Registration
| Role | Username | Password |
|:---|:---|:---|
| **Admin** | `admin` | `admin123` |
| **Customers** | Click **New account (Register)** in the app to create fresh Sender & Receiver accounts (with NID, Phone, Password) | Custom |

## Extended Entity Attributes
* **`users`**: `id`, `username`, `password_hash`, `role`, `full_name`, `phone`, `email`, **`nid_number`**, **`account_status`**, `created_at`
* **`wallets`**: `user_id`, `balance`, **`daily_limit`**, **`daily_spent`**, **`status`**, **`updated_at`**
* **`devices`**: `id`, `user_id`, `device_name`, **`device_type`**, **`ip_address`**, **`location`**, **`is_trusted`**, **`last_used_at`**
* **`transactions`**: `id`, **`trx_id`**, `sender_id`, `receiver_id`, `amount`, **`fee`**, `type`, `device`, **`ip_address`**, **`location`**, `note`, `status`, `risk_score`, `risk_level`, `created_at`
* **`fraud_alerts`**: `id`, `transaction_id`, `user_id`, **`alert_type`**, `risk_score`, `risk_level`, `reasons`, `status`, **`reviewed_by`**, **`reviewed_at`**, **`admin_notes`**, `created_at`

## Fraud detection rules ([fraud.py](file:///c:/Users/Hp/Downloads/wallet_fraud_project/wallet_fraud_project/fraud.py))
| Rule | Score |
|:---|:---|
| Amount above 50,000 Tk | +40 |
| 4 transactions within 10 minutes (Velocity) | +35 |
| Transaction from a new device | +30 |
| Exceeds wallet daily limit (daily_spent + amount > daily_limit) | +30 |

* Score 0–29 -> **LOW**: transaction completes normally with generated `Trx ID`.
* Score 30–59 -> **MEDIUM**: transaction completes + creates an alert for Admin review (Safe/Fraud).
* Score 60+ -> **HIGH**: transaction is held; money does not move until Admin approves or rejects.

## How to test
1. Run `py desktop_app.py`.
2. Click **New account (Register)** to create a Sender account with NID (e.g. `karim`).
3. Click **New account (Register)** to create a Receiver account with NID (e.g. `hasan`).
4. Log in as `karim` -> Dashboard -> use **Add Money** (e.g. `100,000` Tk).
5. Go to **Send Money** -> send `60,000` Tk to `hasan` with Location & new device -> triggers **HIGH** risk score (held for review).
6. Log in as `admin` -> go to **Fraud Alerts** tab to Approve or Reject the held transaction with admin notes.
7. Go to **Transaction Report** tab to filter and export the full report as CSV (includes Trx ID, Location, Fee, etc.).

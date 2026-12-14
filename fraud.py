"""Fraud Detection & Risk Scoring Engine."""
from datetime import datetime, timedelta
from decimal import Decimal

AMOUNT_LIMIT = 50000        # Amount above 50,000 Tk
TX_LIMIT = 4                # 4 or more transactions in 10 minutes
TX_WINDOW_MINUTES = 10

SCORE_HIGH_AMOUNT = 40
SCORE_FAST_TX = 35
SCORE_NEW_DEVICE = 30
SCORE_LIMIT_EXCEEDED = 30

MEDIUM_FROM = 30
HIGH_FROM = 60


def check_fraud(conn, user_id, amount, device, location="Dhaka"):
    """Evaluates transaction risk against rules and returns (score, level, reasons, alert_type)."""
    score, reasons, types = 0, [], []

    # Rule 1: High transfer amount
    if amount > AMOUNT_LIMIT:
        score += SCORE_HIGH_AMOUNT
        reasons.append(f"Amount above 50,000 Tk ({amount:,.0f} Tk)")
        types.append("HIGH_AMOUNT")

    # Rule 2: Fast velocity (transactions within window)
    since = (datetime.now() - timedelta(minutes=TX_WINDOW_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")
    count = conn.execute(
        "SELECT COUNT(*) FROM transactions WHERE sender_id=? AND type='SEND' AND created_at>=?",
        (user_id, since),
    ).fetchone()[0]
    if count + 1 >= TX_LIMIT:
        score += SCORE_FAST_TX
        reasons.append(f"{count + 1} transactions in {TX_WINDOW_MINUTES} minutes")
        types.append("RAPID_TX")

    # Rule 3: Unrecognized device
    known = conn.execute(
        "SELECT 1 FROM devices WHERE user_id=? AND device_name=?", (user_id, device)
    ).fetchone()
    if not known:
        score += SCORE_NEW_DEVICE
        reasons.append(f"New device ({device})")
        types.append("NEW_DEVICE")

    # Rule 4: Daily wallet limit exceeded
    wallet = conn.execute("SELECT daily_limit, daily_spent FROM wallets WHERE user_id=?", (user_id,)).fetchone()
    if wallet:
        daily_spent = Decimal(str(wallet["daily_spent"] or 0))
        daily_limit = Decimal(str(wallet["daily_limit"] or 0))
        new_spent = daily_spent + Decimal(str(amount))
        if new_spent > daily_limit:
            score += SCORE_LIMIT_EXCEEDED
            reasons.append(f"Exceeds daily limit ({new_spent:,.0f} > {daily_limit:,.0f} Tk)")
            types.append("LIMIT_EXCEEDED")

    score = min(score, 100)
    level = "HIGH" if score >= HIGH_FROM else "MEDIUM" if score >= MEDIUM_FROM else "LOW"
    alert_type = ", ".join(types) if types else "NORMAL"
    return score, level, reasons, alert_type

# SimpleBank CLI - SQLite, single-file project
# Usage examples are in the README below.

import argparse
import csv
import os
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

DB_FILE = "bank.db"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def to_cents(amount_str: str) -> int:
    # strict money parsing using Decimal
    amt = Decimal(amount_str).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(amt * 100)


def from_cents(cents: int) -> str:
    return f"{Decimal(cents) / Decimal(100):.2f}"


def get_conn():
    return sqlite3.connect(DB_FILE)


def init_db():
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS accounts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL,
            closed INTEGER NOT NULL DEFAULT 0
        )""")
        cur.execute("""
        CREATE TABLE IF NOT EXISTS transactions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id INTEGER NOT NULL,
            kind TEXT NOT NULL,               -- deposit|withdraw|transfer_in|transfer_out|opening
            amount_cents INTEGER NOT NULL,    -- positive for deposits/in, negative for withdraw/out
            note TEXT,
            transfer_group TEXT,              -- same id string ties a pair of transfer rows
            created_at TEXT NOT NULL,
            FOREIGN KEY(account_id) REFERENCES accounts(id)
        )""")
    print("✅ Database ready.")


def require_db():
    if not os.path.exists(DB_FILE):
        init_db()


def ensure_account_by_name(name: str):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, closed FROM accounts WHERE name = ?", (name,))
        row = cur.fetchone()
        if row:
            if row[1]:
                raise SystemExit(f"❌ Account '{name}' is closed.")
            return row[0]
        raise SystemExit(f"❌ Account '{name}' not found.")


def create_account(name: str, opening: str | None):
    require_db()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO accounts(name, created_at) VALUES(?, ?)",
            (name, now_iso()),
        )
        acc_id = cur.lastrowid
        if opening:
            cents = to_cents(opening)
            cur.execute("""INSERT INTO transactions
               (account_id, kind, amount_cents, note, created_at)
               VALUES(?,?,?,?,?)""",
                        (acc_id, "opening", cents, "Opening balance", now_iso()))
    print(f"✅ Created account '{name}'.")


def list_accounts():
    require_db()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
        SELECT a.name,
               a.created_at,
               a.closed,
               COALESCE(SUM(t.amount_cents),0)
        FROM accounts a
        LEFT JOIN transactions t ON t.account_id = a.id
        GROUP BY a.id
        ORDER BY a.name COLLATE NOCASE
        """)
        rows = cur.fetchall()
    if not rows:
        print("No accounts yet.")
        return
    print("Accounts:")
    for name, created, closed, bal in rows:
        status = "CLOSED" if closed else "ACTIVE"
        print(
            f" • {name:20} | {status:6} | Balance: LKR {from_cents(bal)} | Created: {created}")


def balance(name: str):
    require_db()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT id FROM accounts WHERE name=? AND closed=0", (name,))
        row = cur.fetchone()
        if not row:
            raise SystemExit(f"❌ Active account '{name}' not found.")
        acc_id = row[0]
        cur.execute(
            "SELECT COALESCE(SUM(amount_cents),0) FROM transactions WHERE account_id=?", (acc_id,))
        total = cur.fetchone()[0] or 0
    print(f"💰 Balance for '{name}': LKR {from_cents(total)}")


def deposit(name: str, amount: str, note: str | None):
    require_db()
    acc_id = ensure_account_by_name(name)
    cents = to_cents(amount)
    if cents <= 0:
        raise SystemExit("❌ Amount must be > 0.")
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""INSERT INTO transactions
            (account_id, kind, amount_cents, note, created_at)
            VALUES(?,?,?,?,?)""",
                    (acc_id, "deposit", cents, note or "", now_iso()))
    print(f"✅ Deposited LKR {amount} to '{name}'.")


def withdraw(name: str, amount: str, note: str | None):
    require_db()
    acc_id = ensure_account_by_name(name)
    cents = to_cents(amount)
    if cents <= 0:
        raise SystemExit("❌ Amount must be > 0.")
    # check balance
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT COALESCE(SUM(amount_cents),0) FROM transactions WHERE account_id=?", (acc_id,))
        bal = cur.fetchone()[0] or 0
        if bal < cents:
            raise SystemExit(
                f"❌ Insufficient funds. Available: LKR {from_cents(bal)}")
        cur.execute("""INSERT INTO transactions
            (account_id, kind, amount_cents, note, created_at)
            VALUES(?,?,?,?,?)""",
                    (acc_id, "withdraw", -cents, note or "", now_iso()))
    print(f"✅ Withdrew LKR {amount} from '{name}'.")


def transfer(src: str, dst: str, amount: str, note: str | None):
    require_db()
    if src == dst:
        raise SystemExit("❌ Source and destination must be different.")
    src_id = ensure_account_by_name(src)
    dst_id = ensure_account_by_name(dst)
    cents = to_cents(amount)
    if cents <= 0:
        raise SystemExit("❌ Amount must be > 0.")
    with get_conn() as conn:
        cur = conn.cursor()
        # balance check on source
        cur.execute(
            "SELECT COALESCE(SUM(amount_cents),0) FROM transactions WHERE account_id=?", (src_id,))
        bal = cur.fetchone()[0] or 0
        if bal < cents:
            raise SystemExit(
                f"❌ Insufficient funds in '{src}'. Available: LKR {from_cents(bal)}")
        group = f"tx-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
        ts = now_iso()
        cur.execute("""INSERT INTO transactions
            (account_id, kind, amount_cents, note, transfer_group, created_at)
            VALUES(?,?,?,?,?,?)""",
                    (src_id, "transfer_out", -cents, note or "", group, ts))
        cur.execute("""INSERT INTO transactions
            (account_id, kind, amount_cents, note, transfer_group, created_at)
            VALUES(?,?,?,?,?,?)""",
                    (dst_id, "transfer_in", cents, note or "", group, ts))
    print(f"✅ Transferred LKR {amount} from '{src}' → '{dst}'.")


def history(name: str, limit: int):
    require_db()
    acc_id = ensure_account_by_name(name)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
        SELECT kind, amount_cents, COALESCE(note,''), COALESCE(transfer_group,''), created_at
        FROM transactions
        WHERE account_id=?
        ORDER BY id DESC
        LIMIT ?
        """, (acc_id, limit))
        rows = cur.fetchall()
    if not rows:
        print("No transactions.")
        return
    print(f"Last {len(rows)} transaction(s) for '{name}':")
    for kind, cents, note, grp, ts in rows:
        sign = "+" if cents >= 0 else "-"
        print(f" • {ts} | {kind:12} | {sign}LKR {from_cents(abs(cents))} | {note} {('(group:'+grp+')') if grp else ''}")


def export_csv(name: str, out_path: str):
    require_db()
    acc_id = ensure_account_by_name(name)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
        SELECT id, kind, amount_cents, COALESCE(note,''), COALESCE(transfer_group,''), created_at
        FROM transactions
        WHERE account_id=?
        ORDER BY id
        """, (acc_id,))
        rows = cur.fetchall()

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "kind", "amount", "note",
                        "transfer_group", "created_at"])
        for tid, kind, cents, note, grp, ts in rows:
            writer.writerow([tid, kind, from_cents(cents), note, grp, ts])
    print(f"📄 Exported to {out_path}")


def close_account(name: str):
    require_db()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE accounts SET closed=1 WHERE name=? AND closed=0", (name,))
        if cur.rowcount == 0:
            raise SystemExit(f"❌ Active account '{name}' not found.")
    print(f"🔒 Closed account '{name}'.")


def main():
    parser = argparse.ArgumentParser(
        prog="bank.py",
        description="SimpleBank CLI (SQLite). Monetary values are in LKR."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-db", help="Create the database/tables")

    p_create = sub.add_parser("create", help="Create an account")
    p_create.add_argument("name")
    p_create.add_argument("--opening", help="Opening balance, e.g. 1000.00")

    sub.add_parser("accounts", help="List all accounts")

    p_bal = sub.add_parser("balance", help="Show account balance")
    p_bal.add_argument("name")

    p_dep = sub.add_parser("deposit", help="Deposit money")
    p_dep.add_argument("name")
    p_dep.add_argument("amount")
    p_dep.add_argument("--note")

    p_wd = sub.add_parser("withdraw", help="Withdraw money")
    p_wd.add_argument("name")
    p_wd.add_argument("amount")
    p_wd.add_argument("--note")

    p_tx = sub.add_parser("transfer", help="Transfer between accounts")
    p_tx.add_argument("src")
    p_tx.add_argument("dst")
    p_tx.add_argument("amount")
    p_tx.add_argument("--note")

    p_hist = sub.add_parser("history", help="Show recent transactions")
    p_hist.add_argument("name")
    p_hist.add_argument("--limit", type=int, default=10)

    p_exp = sub.add_parser("export", help="Export statement to CSV")
    p_exp.add_argument("name")
    p_exp.add_argument("path")

    p_close = sub.add_parser("close", help="Close an account")
    p_close.add_argument("name")

    args = parser.parse_args()

    if args.cmd == "init-db":
        init_db()
    elif args.cmd == "create":
        create_account(args.name, args.opening)
    elif args.cmd == "accounts":
        list_accounts()
    elif args.cmd == "balance":
        balance(args.name)
    elif args.cmd == "deposit":
        deposit(args.name, args.amount, args.note)
    elif args.cmd == "withdraw":
        withdraw(args.name, args.amount, args.note)
    elif args.cmd == "transfer":
        transfer(args.src, args.dst, args.amount, args.note)
    elif args.cmd == "history":
        history(args.name, args.limit)
    elif args.cmd == "export":
        export_csv(args.name, args.path)
    elif args.cmd == "close":
        close_account(args.name)


if __name__ == "__main__":
    main()

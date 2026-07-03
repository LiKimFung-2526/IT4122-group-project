"""
Quick RDS / MySQL connection tester.  Run this to prove the app can reach the DB
BEFORE deploying the whole app.

    export DB_HOST=database-1.cotjzekvt78t.us-east-1.rds.amazonaws.com
    export DB_USER=Admin4122
    export DB_PASSWORD='********'          # never commit this
    python test_db.py

It connects, creates the campus_lms database if missing, and lists databases.
"""
import os
import sys
import pymysql

HOST = os.getenv("DB_HOST", "database-1.cotjzekvt78t.us-east-1.rds.amazonaws.com")
USER = os.getenv("DB_USER", "Admin4122")
PASSWORD = os.getenv("DB_PASSWORD")
NAME = os.getenv("DB_NAME", "campus_lms")
PORT = int(os.getenv("DB_PORT", "3306"))

if not PASSWORD:
    sys.exit("❌ Set DB_PASSWORD first:  export DB_PASSWORD='your-rds-password'")

print(f"Connecting to {USER}@{HOST}:{PORT} ...")
try:
    conn = pymysql.connect(host=HOST, user=USER, password=PASSWORD,
                           port=PORT, connect_timeout=8)
except Exception as exc:
    print(f"❌ CANNOT CONNECT: {exc!r}")
    print("   Likely causes:")
    print("   1) RDS 'Publicly accessible' = No, and you are outside its VPC.")
    print("   2) RDS Security Group has no inbound rule for TCP 3306 from your IP.")
    sys.exit(1)

with conn.cursor() as c:
    c.execute("SELECT VERSION()")
    print("✅ CONNECTED. MySQL version:", c.fetchone()[0])
    c.execute(f"CREATE DATABASE IF NOT EXISTS {NAME}")
    print(f"✅ database '{NAME}' is ready")
    c.execute("SHOW DATABASES")
    print("databases:", [r[0] for r in c.fetchall()])
conn.close()
print("Done. The Flask app can now use APP_CONFIG=production.")

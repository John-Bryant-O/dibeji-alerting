import time
import requests
import resend
import os
from datetime import datetime, timezone

# ── Configuration ──────────────────────────────────────────────
LOKI_URL = "https://logs-prod-042.grafana.net"
LOKI_USER = "1539048"
LOKI_API_KEY = os.environ["GRAFANA_CLOUD_API_KEY"]

resend.api_key = os.environ["RESEND_API_KEY"]
ALERT_FROM = "Dibeji Alerts <onboarding@resend.dev>"
ALERT_TO = [
    os.environ["ALERT_EMAIL_CJ"],
    os.environ["ALERT_EMAIL_CJ_WORK"],
    os.environ["ALERT_EMAIL_JASON"],
    os.environ["ALERT_EMAIL_JASON_WORK"],
]

CHECK_INTERVAL_SECONDS = 60
COOLDOWN_MINUTES = 30

# ── Loki query ──────────────────────────────────────────────────
def query_loki_errors():
    now_ns = int(time.time() * 1e9)
    start_ns = int((time.time() - CHECK_INTERVAL_SECONDS) * 1e9)

    response = requests.get(
        f"{LOKI_URL}/loki/api/v1/query_range",
        auth=(LOKI_USER, LOKI_API_KEY),
        params={
            "query": '{container=~".+"} |= "500" |= "error"',
            "start": str(start_ns),
            "end": str(now_ns),
            "limit": 10
        },
        timeout=30
    )

    if response.status_code != 200:
        print(f"Loki query failed: {response.status_code}")
        return []

    results = response.json().get("data", {}).get("result", [])
    errors = []
    for stream in results:
        container = stream["stream"].get("container", "unknown")
        for _, log_line in stream["values"]:
            errors.append({"container": container, "line": log_line})

    return errors

# ── Email sender ─────────────────────────────────────────────────
def send_alert_email(errors):
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    error_rows = "".join([
        f"<tr><td style='padding:8px;border-bottom:1px solid #333;color:#ff6b6b;font-family:monospace;font-size:12px'>"
        f"[{e['container']}]</td>"
        f"<td style='padding:8px;border-bottom:1px solid #333;font-family:monospace;font-size:12px'>"
        f"{e['line']}</td></tr>"
        for e in errors
    ])

    html = f"""
    <div style="font-family:sans-serif;max-width:800px;margin:0 auto;background:#1a1a1a;color:#e0e0e0;padding:24px;border-radius:8px">
        <h2 style="color:#ff6b6b;margin-top:0">🚨 500 Error Alert — Dibeji Services</h2>
        <p><strong>Time:</strong> {timestamp}</p>
        <p><strong>Errors detected in last {CHECK_INTERVAL_SECONDS} seconds:</strong> {len(errors)}</p>
        <hr style="border-color:#333">
        <h3>Error Details</h3>
        <table style="width:100%;border-collapse:collapse">
            <thead>
                <tr>
                    <th style="text-align:left;padding:8px;background:#2a2a2a;color:#999">Container</th>
                    <th style="text-align:left;padding:8px;background:#2a2a2a;color:#999">Error Message</th>
                </tr>
            </thead>
            <tbody>
                {error_rows}
            </tbody>
        </table>
        <hr style="border-color:#333">
        <p style="color:#666;font-size:12px">Dibeji automated monitoring — check Grafana for full stack traces</p>
    </div>
    """

    params: resend.Emails.SendParams = {
        "from": ALERT_FROM,
        "to": ALERT_TO,
        "subject": f"🚨 500 Error Alert — {len(errors)} error(s) detected in Dibeji services",
        "html": html
    }
    email = resend.Emails.send(params)
    print(f"Alert email sent: {email}")

def send_resolution_email():
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    params: resend.Emails.SendParams = {
        "from": ALERT_FROM,
        "to": ALERT_TO,
        "subject": "✅ 500 Errors Resolved — Dibeji Services",
        "html": f"""
        <div style="font-family:sans-serif;max-width:800px;margin:0 auto;background:#1a1a1a;color:#e0e0e0;padding:24px;border-radius:8px">
            <h2 style="color:#51cf66;margin-top:0">✅ 500 Errors Resolved — Dibeji Services</h2>
            <p><strong>Time:</strong> {timestamp}</p>
            <p>No 500 errors detected in the last {CHECK_INTERVAL_SECONDS} seconds.</p>
            <p>The previously reported errors appear to have resolved.</p>
            <hr style="border-color:#333">
            <p style="color:#666;font-size:12px">Dibeji automated monitoring</p>
        </div>
        """
    }
    email = resend.Emails.send(params)
    print(f"Resolution email sent: {email}")

# ── Main loop ────────────────────────────────────────────────────
def main():
    print("Dibeji error alerting service started")
    alerted = False
    last_alert_time = None

    while True:
        try:
            errors = query_loki_errors()

            if errors:
                now = time.time()
                should_alert = (
                    not alerted or
                    (last_alert_time and (now - last_alert_time) > COOLDOWN_MINUTES * 60)
                )

                if should_alert:
                    send_alert_email(errors)
                    alerted = True
                    last_alert_time = now
                else:
                    print(f"Errors found but in cooldown — skipping email")

            else:
                if alerted:
                    send_resolution_email()
                    alerted = False
                    last_alert_time = None
                else:
                    print("No errors found — all clear")

        except Exception as e:
            print(f"Monitor error: {e}")

        time.sleep(CHECK_INTERVAL_SECONDS)

if __name__ == "__main__":
    main()

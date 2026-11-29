import json
import subprocess
import sys
import time

want = "8d75aa6ec956b8c380219b2c10e03ddddcddf0a5"
for _ in range(20):
    time.sleep(30)
    raw = subprocess.check_output(
        ["gh", "pr", "view", "225", "--json", "headRefOid,statusCheckRollup"],
        text=True,
    )
    data = json.loads(raw)
    if data["headRefOid"] != want:
        print("head moved", data["headRefOid"][:12], flush=True)
        sys.exit(3)
    rows = data["statusCheckRollup"]
    failed = [row["name"] for row in rows if row.get("conclusion") in ("FAILURE", "CANCELLED", "TIMED_OUT")]
    pending = [row["name"] for row in rows if row.get("status") != "COMPLETED"]
    summary = next((row.get("conclusion") for row in rows if row.get("name") == "CI Summary"), "")
    print("pending=%s summary=%s failed=%s" % (len(pending), summary, ",".join(failed)), flush=True)
    if failed:
        sys.exit(1)
    if summary == "SUCCESS" and not pending:
        sys.exit(0)
sys.exit(2)

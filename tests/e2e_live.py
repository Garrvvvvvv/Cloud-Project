"""Live end-to-end smoke test against the deployed stack, using the two demo accounts.

    python tests/e2e_live.py http://<site-url>

Needs the stack deployed with EnableDemoAccounts=true. Creates two reports (one lost, one found, same photo),
checks Rekognition tagging + matching + photo URLs, then deletes both reports. Needs: pip install requests pillow
"""
import io
import json
import random
import sys
import time

import requests
from PIL import Image, ImageDraw

site = sys.argv[1].rstrip("/")
cfg = json.loads(requests.get(site + "/config.js", timeout=20).text.split("=", 1)[1].strip().rstrip(";"))
demo = cfg.get("demoAccounts") or sys.exit("FAIL: config.js has no demoAccounts (EnableDemoAccounts=false?)")
print("config.js demo accounts:", [a["name"] for a in demo])
fails = 0


def check(ok, msg):
    global fails
    print(("ok   " if ok else "FAIL ") + msg)
    fails += (not ok)


def login(a):
    r = requests.post(f"https://cognito-idp.{cfg['region']}.amazonaws.com/", timeout=20,
                      headers={"Content-Type": "application/x-amz-json-1.1", "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth"},
                      json={"AuthFlow": "USER_PASSWORD_AUTH", "ClientId": cfg["clientId"],
                            "AuthParameters": {"USERNAME": a["email"], "PASSWORD": a["password"]}})
    return r.json()["AuthenticationResult"]["IdToken"] if r.ok else None


tok = {a["name"]: login(a) for a in demo}
check(all(tok.values()), "both demo accounts can sign in (what the 'Sign in as demo' buttons do)")
alice, bob = {"Authorization": tok["Demo Alice"]}, {"Authorization": tok["Demo Bob"]}
api = cfg["apiUrl"]
check(requests.get(api + "/items", timeout=20).status_code == 401, "API still rejects calls without a token")
check(requests.get(api + "/items", headers=alice, timeout=20).status_code == 200, "Alice's token is accepted by the API")

# a photo with some structure (a simple 'bag' drawing) so Rekognition has something to look at
random.seed(7)
img = Image.new("RGB", (640, 480), (235, 235, 235))
d = ImageDraw.Draw(img)
d.rounded_rectangle((170, 140, 470, 420), 40, fill=(25, 25, 25))
d.rounded_rectangle((230, 60, 410, 180), 60, outline=(25, 25, 25), width=22)
d.rectangle((210, 300, 430, 380), fill=(60, 60, 60))
d.ellipse((300, 330, 340, 370), fill=(200, 160, 40))
buf = io.BytesIO()
img.save(buf, "JPEG", quality=90)
photo = buf.getvalue()

made = []


def report(who, kind, title):
    r = requests.post(api + "/items", headers=who, timeout=30, json={
        "type": kind, "title": title, "category": "Bags", "location": "Library", "date": time.strftime("%Y-%m-%d"),
        "description": "black backpack with a gold zip", "contentType": "image/jpeg"})
    assert r.status_code == 201, r.text
    out = r.json()
    up = requests.post(out["upload"]["url"], data=out["upload"]["fields"], files={"file": ("photo.jpg", photo, "image/jpeg")}, timeout=60)
    check(up.status_code in (200, 204), f"{kind}: photo uploaded to S3 via presigned POST (HTTP {up.status_code})")
    made.append((who, out["item"]["itemId"]))
    return out["item"]["itemId"]


def wait_processed(who, item_id):
    for _ in range(30):
        it = requests.get(f"{api}/items/{item_id}", headers=who, timeout=20).json()["item"]
        if it["processed"]:
            return it
        time.sleep(2)
    return it


try:
    lost_id = report(alice, "lost", "Black backpack")
    lost = wait_processed(alice, lost_id)
    check(lost["processed"], "lost report processed by the processor Lambda (S3 event -> Rekognition -> DynamoDB)")
    print("     Rekognition labels:", lost["labels"])
    check(len(lost["labels"]) > 0, "Rekognition returned tags for the photo")
    check("photoUrl" in lost and requests.get(lost["photoUrl"], timeout=20).status_code == 200, "photo is viewable through a presigned URL")

    found_id = report(bob, "found", "Backpack found near library")
    found = wait_processed(bob, found_id)
    check(found["processed"], "found report processed")
    time.sleep(3)
    m = requests.get(f"{api}/items/{lost_id}/matches", headers=alice, timeout=20).json()["matches"]
    check(any(x["item"]["itemId"] == found_id for x in m), f"matching found Bob's report for Alice (scores: {[x['score'] for x in m]})")
    check(requests.get(f"{api}/items/{lost_id}/matches", headers=bob, timeout=20).status_code == 403, "Bob cannot read Alice's matches")
    listed = requests.get(api + "/items", headers=bob, timeout=20).json()["items"]
    check({lost_id, found_id} <= {i["itemId"] for i in listed}, "both reports visible in the shared list")
    check(all("ownerEmail" not in i for i in listed), "owner e-mail is never exposed in the API")
    st = requests.get(api + "/stats", headers=bob, timeout=20).json()
    print("     stats:", st)
finally:
    for who, item_id in made:
        r = requests.delete(f"{api}/items/{item_id}", headers=who, timeout=20)
        check(r.status_code == 200, f"cleanup: deleted test report {item_id[:8]}")

print("\nALL LIVE CHECKS PASSED" if not fails else f"\n{fails} LIVE CHECK(S) FAILED")
sys.exit(1 if fails else 0)

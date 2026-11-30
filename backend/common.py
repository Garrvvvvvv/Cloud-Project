"""Shared helpers for the CampusFind Lambda functions (DynamoDB, SES, matching)."""
import html
import json
import logging
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Attr, Key

from matching import THRESHOLD, score_pair

log = logging.getLogger()
log.setLevel(logging.INFO)

_table = None
_ses = None
_site_url = None


def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return _table


class _Enc(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        if isinstance(o, set):
            return sorted(o)
        return super().default(o)


def response(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
        "body": json.dumps(body, cls=_Enc),
    }


def query_all(max_pages=4, **kwargs):
    items, pages = [], 0
    while True:
        resp = table().query(**kwargs)
        items.extend(resp.get("Items", []))
        pages += 1
        if "LastEvaluatedKey" not in resp or pages >= max_pages:
            return items
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def public_item(it, uid=None):
    """Strip private fields (owner email/id) before returning an item to a client."""
    out = {k: it.get(k) for k in (
        "itemId", "type", "status", "title", "description", "category",
        "location", "date", "labels", "createdAt", "processed")}
    out["labels"] = sorted(out.get("labels") or [])
    out["hasPhoto"] = bool(it.get("photoKey"))
    out["mine"] = uid is not None and it.get("ownerId") == uid
    out["reporter"] = (it.get("ownerName") or "A student").split(" ")[0]
    out["matchCount"] = len(it.get("matches") or [])
    return out


def find_matches(item, limit=5):
    """Return [(other_item, score, breakdown)] sorted best first."""
    other_type = "found" if item["type"] == "lost" else "lost"
    candidates = query_all(
        IndexName="type-index",
        KeyConditionExpression=Key("type").eq(other_type),
        FilterExpression=Attr("status").eq("open") & Attr("processed").eq(True)
        & Attr("ownerId").ne(item["ownerId"]),
        ScanIndexForward=False,
        Limit=300,
    )
    threshold = float(os.environ.get("MATCH_THRESHOLD", THRESHOLD))
    scored = []
    for c in candidates:
        s, why = score_pair(item, c)
        if s >= threshold:
            scored.append((c, s, why))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:limit]


# ---------------------------------------------------------------- email ----
def site_url():
    global _site_url
    if _site_url is None:
        try:
            ssm = boto3.client("ssm")
            _site_url = ssm.get_parameter(Name=os.environ["SITE_URL_PARAM"])["Parameter"]["Value"]
        except Exception:  # noqa: BLE001 - email still works without the link
            log.exception("could not read site url")
            _site_url = ""
    return _site_url


def send_email(to, subject, text, body_html):
    global _ses
    if not to:
        return False
    if _ses is None:
        _ses = boto3.client("ses")
    try:
        _ses.send_email(
            Source=os.environ["SENDER_EMAIL"],
            Destination={"ToAddresses": [to]},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {"Text": {"Data": text, "Charset": "UTF-8"},
                         "Html": {"Data": body_html, "Charset": "UTF-8"}},
            },
        )
        log.info("email sent to %s", to)
        return True
    except Exception:  # noqa: BLE001 - SES sandbox rejects unverified recipients
        log.exception("SES send failed for %s", to)
        return False


def notify_pair(mine, other, score):
    """Email the owner of `mine` about a possible match with `other`."""
    e = html.escape
    pct = int(round(score * 100))
    link = site_url()
    kind = "lost" if mine["type"] == "lost" else "found"
    other_kind = "found" if other["type"] == "found" else "lost"
    subject = f'CampusFind: possible match for your {kind} item "{mine["title"]}"'
    labels = ", ".join(sorted(other.get("labels") or [])[:8]) or "-"
    text = (
        f'Hi {mine.get("ownerName") or "there"},\n\n'
        f'We found a possible match ({pct}%) for your {kind} report "{mine["title"]}".\n\n'
        f'Matching {other_kind} report:\n'
        f'  Title:    {other["title"]}\n'
        f'  Where:    {other.get("location", "-")}\n'
        f'  When:     {other.get("date", "-")}\n'
        f'  Tags:     {labels}\n'
        f'  Contact:  {other.get("ownerEmail", "-")}\n\n'
        f'{("Open CampusFind: " + link) if link else ""}\n\n'
        "- CampusFind (Thapar Institute)"
    )
    body = (
        f'<div style="font-family:Arial,sans-serif;max-width:520px">'
        f'<h2 style="color:#0f766e">Possible match found ({pct}%)</h2>'
        f'<p>Hi {e(mine.get("ownerName") or "there")}, a {e(other_kind)} report looks like your '
        f'{e(kind)} item <b>{e(mine["title"])}</b>.</p>'
        f'<table style="border-collapse:collapse">'
        f'<tr><td><b>Title</b></td><td>&nbsp;{e(other["title"])}</td></tr>'
        f'<tr><td><b>Where</b></td><td>&nbsp;{e(other.get("location", "-"))}</td></tr>'
        f'<tr><td><b>When</b></td><td>&nbsp;{e(other.get("date", "-"))}</td></tr>'
        f'<tr><td><b>Tags</b></td><td>&nbsp;{e(labels)}</td></tr>'
        f'<tr><td><b>Contact</b></td><td>&nbsp;{e(other.get("ownerEmail", "-"))}</td></tr></table>'
        + (f'<p><a href="{e(link)}">Open CampusFind</a></p>' if link else "")
        + '<p style="color:#666;font-size:12px">CampusFind - Thapar Institute of Engineering &amp; Technology</p></div>'
    )
    return send_email(mine.get("ownerEmail"), subject, text, body)

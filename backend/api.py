"""API Lambda behind API Gateway (REST, Cognito authorizer, proxy integration).

Routes (all require a valid Cognito ID token):
  GET    /items?type=&q=&category=&mine=1&status=   list / search reports
  POST   /items                                     create report (+ presigned S3 upload form)
  GET    /items/{id}                                one report
  GET    /items/{id}/matches                        possible matches (owner only)
  POST   /items/{id}/resolve                        mark as resolved (owner only)
  DELETE /items/{id}                                delete (owner only)
  GET    /stats                                     counters for the home page
"""
import json
import os
import uuid
from datetime import date, datetime, timezone

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.config import Config
from botocore.exceptions import ClientError

from common import find_matches, log, public_item as _public_item, query_all, response, table

CATEGORIES = ["Bags", "Electronics", "Wallets & Cards", "Keys", "Clothing",
              "Books & Stationery", "Water Bottles", "Jewellery & Watches", "ID Cards", "Other"]
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_PHOTO_BYTES = 5 * 1024 * 1024

REGION = os.environ.get("AWS_REGION", "ap-south-1")
_s3 = boto3.client("s3", region_name=REGION,
                   config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
_lambda = boto3.client("lambda")


def public_item(item, uid=None):
    """Public view of an item. Without CloudFront, photos get a short-lived presigned GET URL."""
    out = _public_item(item, uid)
    if item.get("photoKey") and os.environ.get("SIGN_PHOTO_URLS") == "true":
        out["photoUrl"] = _s3.generate_presigned_url(
            "get_object", Params={"Bucket": os.environ["PHOTOS_BUCKET"], "Key": item["photoKey"]},
            ExpiresIn=3600)
    return out


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def _body(event):
    try:
        return json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        raise HttpError(400, "Body must be valid JSON")


def _clean(value, name, max_len, required=True):
    value = (value or "").strip() if isinstance(value, str) else ""
    if required and not value:
        raise HttpError(400, f"{name} is required")
    if len(value) > max_len:
        raise HttpError(400, f"{name} must be at most {max_len} characters")
    return value


def _get_item(item_id):
    item = table().get_item(Key={"itemId": item_id}).get("Item")
    if not item:
        raise HttpError(404, "Report not found")
    return item


def _owned(item_id, uid):
    item = _get_item(item_id)
    if item.get("ownerId") != uid:
        raise HttpError(403, "Only the reporter can do this")
    return item


# ------------------------------------------------------------- handlers ----
def create_item(event, user):
    b = _body(event)
    kind = b.get("type")
    if kind not in ("lost", "found"):
        raise HttpError(400, "type must be 'lost' or 'found'")
    category = b.get("category")
    if category not in CATEGORIES:
        raise HttpError(400, "Unknown category")
    when = _clean(b.get("date"), "date", 10)
    try:
        parsed = date.fromisoformat(when)
    except ValueError:
        raise HttpError(400, "date must be YYYY-MM-DD")
    if (parsed - datetime.now(timezone.utc).date()).days > 1:  # 1 day slack for timezones
        raise HttpError(400, "date cannot be in the future")

    content_type = b.get("contentType")
    if content_type and content_type not in IMAGE_TYPES:
        raise HttpError(400, "Photo must be JPEG, PNG or WebP")

    item_id = str(uuid.uuid4())
    item = {
        "itemId": item_id, "type": kind, "status": "open", "processed": False,
        "title": _clean(b.get("title"), "title", 80),
        "description": _clean(b.get("description"), "description", 500, required=False),
        "category": category,
        "location": _clean(b.get("location"), "location", 100),
        "date": when, "labels": [],
        "createdAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "ownerId": user["sub"], "ownerEmail": user["email"], "ownerName": user["name"],
    }
    out = {}
    if content_type:
        item["photoKey"] = f"photos/{item_id}"
        out["upload"] = _s3.generate_presigned_post(
            os.environ["PHOTOS_BUCKET"], item["photoKey"],
            Fields={"Content-Type": content_type},
            Conditions=[{"Content-Type": content_type}, ["content-length-range", 1, MAX_PHOTO_BYTES]],
            ExpiresIn=300,
        )
    table().put_item(Item=item)
    if not content_type:  # no photo -> nothing to wait for, match straight away
        _lambda.invoke(FunctionName=os.environ["PROCESSOR_FUNCTION"], InvocationType="Event",
                       Payload=json.dumps({"itemId": item_id}).encode())
    out["item"] = public_item(item, user["sub"])
    return response(201, out)


def list_items(event, user):
    q = event.get("queryStringParameters") or {}
    status = q.get("status", "open")
    if q.get("mine"):
        items = query_all(IndexName="owner-index", KeyConditionExpression=Key("ownerId").eq(user["sub"]),
                          ScanIndexForward=False, Limit=200)
    else:
        types = [q["type"]] if q.get("type") in ("lost", "found") else ["lost", "found"]
        items = []
        for t in types:
            kw = dict(IndexName="type-index", KeyConditionExpression=Key("type").eq(t),
                      ScanIndexForward=False, Limit=200)
            if status != "all":
                kw["FilterExpression"] = Attr("status").eq(status)
            items.extend(query_all(max_pages=2, **kw))
    if q.get("category"):
        items = [i for i in items if i.get("category") == q["category"]]
    if q.get("q"):
        needle = q["q"].lower()
        items = [i for i in items if needle in " ".join([
            i.get("title", ""), i.get("description", ""), i.get("location", ""),
            i.get("category", ""), " ".join(i.get("labels") or [])]).lower()]
    items.sort(key=lambda i: i["createdAt"], reverse=True)
    return response(200, {"items": [public_item(i, user["sub"]) for i in items[:100]]})


def get_item(item_id, user):
    return response(200, {"item": public_item(_get_item(item_id), user["sub"])})


def get_matches(item_id, user):
    item = _owned(item_id, user["sub"])
    out = [{"score": s, "why": why, "item": public_item(o, user["sub"])}
           for o, s, why in find_matches(item)]
    return response(200, {"matches": out})


def resolve_item(item_id, user):
    _owned(item_id, user["sub"])
    table().update_item(
        Key={"itemId": item_id},
        UpdateExpression="SET #s = :r, resolvedAt = :now",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":r": "resolved", ":now": datetime.now(timezone.utc).isoformat(timespec="seconds")},
    )
    return response(200, {"ok": True})


def delete_item(item_id, user):
    item = _owned(item_id, user["sub"])
    table().delete_item(Key={"itemId": item_id})
    if item.get("photoKey"):
        try:
            _s3.delete_object(Bucket=os.environ["PHOTOS_BUCKET"], Key=item["photoKey"])
        except ClientError:
            log.exception("could not delete photo for %s", item_id)
    return response(200, {"ok": True})


def stats():
    counts = {"lost": 0, "found": 0, "resolved": 0}
    for t in ("lost", "found"):
        for it in query_all(max_pages=3, IndexName="type-index", KeyConditionExpression=Key("type").eq(t),
                            ProjectionExpression="#s", ExpressionAttributeNames={"#s": "status"}):
            if it.get("status") == "resolved":
                counts["resolved"] += 1
            else:
                counts[t] += 1
    return response(200, counts)


# --------------------------------------------------------------- router ----
def handler(event, context):
    try:
        claims = event["requestContext"]["authorizer"]["claims"]
        user = {"sub": claims["sub"], "email": claims.get("email", ""),
                "name": claims.get("name") or claims.get("email", "").split("@")[0]}
        method = event["httpMethod"]
        parts = [p for p in (event.get("pathParameters") or {}).get("proxy", "").split("/") if p]
        log.info("%s /%s by %s", method, "/".join(parts), user["sub"])

        if parts == ["items"]:
            if method == "GET":
                return list_items(event, user)
            if method == "POST":
                return create_item(event, user)
        elif parts == ["stats"] and method == "GET":
            return stats()
        elif len(parts) == 2 and parts[0] == "items":
            if method == "GET":
                return get_item(parts[1], user)
            if method == "DELETE":
                return delete_item(parts[1], user)
        elif len(parts) == 3 and parts[0] == "items":
            if parts[2] == "matches" and method == "GET":
                return get_matches(parts[1], user)
            if parts[2] == "resolve" and method == "POST":
                return resolve_item(parts[1], user)
        raise HttpError(404, "Not found")
    except HttpError as e:
        return response(e.status, {"error": e.message})
    except Exception:  # noqa: BLE001
        log.exception("unhandled error")
        return response(500, {"error": "Internal error"})

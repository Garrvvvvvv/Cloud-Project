"""Processor Lambda.

Triggered by S3 (photo uploaded to photos/<itemId>) or invoked directly by the API
with {"itemId": ...} for reports without a photo. Steps:
  1. Rekognition DetectLabels on the photo -> descriptive tags (+ dominant colours)
  2. save the tags on the item and mark it processed
  3. match against open reports of the opposite type
  4. email both owners for every match above the threshold
"""
import os
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from common import find_matches, log, notify_pair, table

_rek = None


def rekognition():
    global _rek
    if _rek is None:
        _rek = boto3.client("rekognition")
    return _rek


def detect_labels(bucket, key):
    image = {"S3Object": {"Bucket": bucket, "Name": key}}
    labels = set()
    try:
        resp = rekognition().detect_labels(
            Image=image, MaxLabels=15, MinConfidence=70,
            Features=["GENERAL_LABELS", "IMAGE_PROPERTIES"],
            Settings={"ImageProperties": {"MaxDominantColors": 3}},
        )
        for c in resp.get("ImageProperties", {}).get("DominantColors", []):
            if c.get("PixelPercent", 0) >= 15 and c.get("SimplifiedColor"):
                labels.add(c["SimplifiedColor"].lower())
    except (TypeError, ValueError, BotoCoreError, ClientError) as exc:
        log.warning("feature call failed (%s) - falling back to plain DetectLabels", exc)
        resp = rekognition().detect_labels(Image=image, MaxLabels=15, MinConfidence=70)
    for lab in resp.get("Labels", []):
        labels.add(lab["Name"].lower())
        for parent in lab.get("Parents", []):
            labels.add(parent["Name"].lower())
    return sorted(labels)


def process(item_id):
    item = table().get_item(Key={"itemId": item_id}).get("Item")
    if not item:
        log.warning("item %s not found", item_id)
        return
    if item.get("processed"):
        log.info("item %s already processed", item_id)
        return

    labels = []
    if item.get("photoKey"):
        try:
            labels = detect_labels(os.environ["PHOTOS_BUCKET"], item["photoKey"])
            log.info("item %s labels: %s", item_id, labels)
        except Exception:  # noqa: BLE001 - never lose the report because tagging failed
            log.exception("Rekognition failed for %s", item_id)

    try:
        table().update_item(
            Key={"itemId": item_id},
            UpdateExpression="SET #l = :l, #p = :t, processedAt = :now",
            ConditionExpression="attribute_exists(itemId) AND attribute_not_exists(processedAt)",
            ExpressionAttributeNames={"#l": "labels", "#p": "processed"},   # 'processed' is a DynamoDB reserved word
            ExpressionAttributeValues={
                ":l": labels, ":t": True,
                ":now": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return  # another invocation got there first
        raise

    item["labels"] = labels
    matches = find_matches(item)
    log.info("item %s -> %d match(es)", item_id, len(matches))
    if not matches:
        return

    table().update_item(
        Key={"itemId": item_id},
        UpdateExpression="SET #m = :m",
        ExpressionAttributeNames={"#m": "matches"},
        ExpressionAttributeValues={":m": [{"itemId": o["itemId"], "score": str(s)} for o, s, _ in matches]},
    )
    for other, score, _ in matches:
        notify_pair(item, other, score)   # tell the new reporter
        notify_pair(other, item, score)   # tell the owner of the existing report


def handler(event, context):
    ids = []
    for rec in event.get("Records", []):
        key = unquote_plus(rec["s3"]["object"]["key"])
        if key.startswith("photos/"):
            ids.append(key.split("/", 1)[1])
    if event.get("itemId"):
        ids.append(event["itemId"])
    for item_id in ids:
        try:
            process(item_id)
        except Exception:  # noqa: BLE001
            log.exception("processing %s failed", item_id)
            raise
    return {"processed": ids}

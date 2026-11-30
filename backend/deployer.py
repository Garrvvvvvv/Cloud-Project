"""CloudFormation custom resource: publishes the static site to S3.

Copies the bundled ./site files into the site bucket and writes config.js with the
stack's real IDs (Cognito pool/client, API URL). On stack delete it empties both
buckets so CloudFormation can remove them.
"""
import json
import mimetypes
import os
import urllib.request

import boto3

s3 = boto3.client("s3")
SITE_DIR = os.path.join(os.environ.get("LAMBDA_TASK_ROOT", "."), "site")


def deploy(p):
    config = (
        "window.CAMPUSFIND = " + json.dumps({
            "region": p["Region"], "userPoolId": p["UserPoolId"],
            "clientId": p["ClientId"], "apiUrl": p["ApiUrl"],
        }, indent=2) + ";\n"
    )
    s3.put_object(Bucket=p["SiteBucket"], Key="config.js", Body=config.encode(),
                  ContentType="text/javascript; charset=utf-8", CacheControl="no-store")
    for name in sorted(os.listdir(SITE_DIR)):
        if name == "config.js":
            continue
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        with open(os.path.join(SITE_DIR, name), "rb") as fh:
            s3.put_object(Bucket=p["SiteBucket"], Key=name, Body=fh.read(),
                          ContentType=ctype, CacheControl="no-cache")


def empty_bucket(bucket):
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket):
        objs = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if objs:
            s3.delete_objects(Bucket=bucket, Delete={"Objects": objs})


def send(event, context, status, reason=""):
    body = json.dumps({
        "Status": status, "Reason": reason or f"See CloudWatch log {context.log_stream_name}",
        "PhysicalResourceId": event.get("PhysicalResourceId") or "campusfind-site",
        "StackId": event["StackId"], "RequestId": event["RequestId"],
        "LogicalResourceId": event["LogicalResourceId"], "Data": {},
    }).encode()
    req = urllib.request.Request(event["ResponseURL"], data=body, method="PUT",
                                 headers={"Content-Type": "", "Content-Length": str(len(body))})
    urllib.request.urlopen(req, timeout=20)


def handler(event, context):
    print(json.dumps({k: v for k, v in event.items() if k != "ResponseURL"}))
    props = event.get("ResourceProperties", {})
    try:
        if event["RequestType"] in ("Create", "Update"):
            deploy(props)
        elif event["RequestType"] == "Delete":
            for b in (props.get("SiteBucket"), props.get("PhotosBucket")):
                if b:
                    empty_bucket(b)
        send(event, context, "SUCCESS")
    except Exception as exc:  # noqa: BLE001
        print("FAILED:", exc)
        send(event, context, "FAILED", str(exc)[:500])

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
cognito = boto3.client("cognito-idp")
SITE_DIR = os.path.join(os.environ.get("LAMBDA_TASK_ROOT", "."), "site")


def sync_demo_users(p):
    """Create (or remove) the two shared demo users; return the list shown on the login page."""
    enabled = p.get("DemoEnabled") == "true"
    accounts = []
    for name, email in (("Demo Alice", p.get("DemoEmailA")), ("Demo Bob", p.get("DemoEmailB"))):
        if not email:
            continue
        if enabled:
            try:
                cognito.admin_create_user(
                    UserPoolId=p["UserPoolId"], Username=email, MessageAction="SUPPRESS",
                    UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"},
                                    {"Name": "name", "Value": name}])
            except cognito.exceptions.UsernameExistsException:
                pass
            cognito.admin_set_user_password(UserPoolId=p["UserPoolId"], Username=email,
                                            Password=p["DemoPassword"], Permanent=True)
            accounts.append({"name": name, "email": email, "password": p["DemoPassword"]})
        else:
            try:
                cognito.admin_delete_user(UserPoolId=p["UserPoolId"], Username=email)
            except cognito.exceptions.UserNotFoundException:
                pass
    return accounts


def deploy(p):
    config = (
        "window.CAMPUSFIND = " + json.dumps({
            "region": p["Region"], "userPoolId": p["UserPoolId"],
            "clientId": p["ClientId"], "apiUrl": p["ApiUrl"],
            "demoAccounts": sync_demo_users(p),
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

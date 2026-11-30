"""End-to-end test of the real Lambda handlers against simulated AWS (moto).

Needs:  pip install "moto[dynamodb,s3,ses,ssm,rekognition]" boto3
Run:    python tests/test_backend_local.py

Rekognition is replaced by a stub that returns chosen labels (moto only returns canned ones).
"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.update({
    "AWS_DEFAULT_REGION": "ap-south-1", "AWS_REGION": "ap-south-1",
    "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test",
    "TABLE_NAME": "campusfind-items", "PHOTOS_BUCKET": "campusfind-photos-test",
    "PROCESSOR_FUNCTION": "campusfind-processor", "SIGN_PHOTO_URLS": "true",
    "SENDER_EMAIL": "sender@thapar.edu", "SITE_URL_PARAM": "/campusfind/site-url",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import boto3  # noqa: E402
from moto import mock_aws  # noqa: E402
from moto.core import DEFAULT_ACCOUNT_ID  # noqa: E402
from moto.ses import ses_backends  # noqa: E402

TODAY = __import__("datetime").date.today().isoformat()
ALICE = {"sub": "u-alice", "email": "alice@thapar.edu", "name": "Alice Kumar"}
BOB = {"sub": "u-bob", "email": "bob@thapar.edu", "name": "Bob Singh"}


def call(api, user, method, path, body=None, query=None):
    event = {"httpMethod": method, "pathParameters": {"proxy": path}, "queryStringParameters": query,
             "body": json.dumps(body) if body is not None else None,
             "requestContext": {"authorizer": {"claims": user}}}
    r = api.handler(event, None)
    return r["statusCode"], json.loads(r["body"])


class FakeRekognition:
    def __init__(self, labels):
        self.labels = labels

    def detect_labels(self, **kw):
        return {"Labels": [{"Name": n, "Confidence": 99.0, "Parents": []} for n in self.labels],
                "ImageProperties": {"DominantColors": [{"SimplifiedColor": "black", "PixelPercent": 60.0}]}}


@mock_aws
class BackendFlow(unittest.TestCase):
    def setUp(self):
        import common
        common._table = None
        common._ses = None
        common._site_url = None
        ddb = boto3.client("dynamodb")
        ddb.create_table(
            TableName="campusfind-items", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"} for a in ("itemId", "type", "ownerId", "createdAt")],
            KeySchema=[{"AttributeName": "itemId", "KeyType": "HASH"}],
            GlobalSecondaryIndexes=[
                {"IndexName": "type-index", "Projection": {"ProjectionType": "ALL"},
                 "KeySchema": [{"AttributeName": "type", "KeyType": "HASH"}, {"AttributeName": "createdAt", "KeyType": "RANGE"}]},
                {"IndexName": "owner-index", "Projection": {"ProjectionType": "ALL"},
                 "KeySchema": [{"AttributeName": "ownerId", "KeyType": "HASH"}, {"AttributeName": "createdAt", "KeyType": "RANGE"}]}])
        boto3.client("s3").create_bucket(Bucket="campusfind-photos-test",
                                         CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        ses = boto3.client("ses")
        for addr in ("sender@thapar.edu", "alice@thapar.edu", "bob@thapar.edu"):
            ses.verify_email_identity(EmailAddress=addr)
        boto3.client("ssm").put_parameter(Name="/campusfind/site-url", Value="http://site.example", Type="String")
        import api
        import processor
        self.api, self.processor = api, processor
        # no real Lambda here: "async invoke" runs the processor in-process
        api._lambda = mock.Mock()
        api._lambda.invoke.side_effect = lambda **kw: processor.process(json.loads(kw["Payload"])["itemId"])

    def _report(self, user, kind, labels, title, loc="Library", day=TODAY, cat="Bags"):
        code, out = call(self.api, user, "POST", "items", {
            "type": kind, "title": title, "category": cat, "location": loc, "date": day,
            "description": f"{title} {loc}", "contentType": "image/jpeg"})
        self.assertEqual(code, 201, out)
        up = out["upload"]
        self.assertIn("campusfind-photos-test", up["url"])
        self.assertIn("policy", up["fields"])
        policy = __import__("base64").b64decode(up["fields"]["policy"]).decode()
        self.assertIn("content-length-range", policy)  # 5 MB cap is enforced by S3
        item_id = out["item"]["itemId"]
        boto3.client("s3").put_object(Bucket="campusfind-photos-test", Key=f"photos/{item_id}", Body=b"jpegbytes")
        self.processor.rekognition = lambda: FakeRekognition(labels)
        self.processor.handler({"Records": [{"s3": {"object": {"key": f"photos/{item_id}"}}}]}, None)
        return item_id

    def test_full_flow(self):
        # 1. Alice reports a lost bag with a photo; nothing to match yet
        lost = self._report(ALICE, "lost", ["backpack", "bag"], "Black backpack")
        code, out = call(self.api, ALICE, "GET", f"items/{lost}")
        self.assertTrue(out["item"]["processed"])
        self.assertIn("backpack", out["item"]["labels"])
        self.assertIn("black", out["item"]["labels"])      # dominant colour tag
        self.assertIn("photoUrl", out["item"])             # presigned GET (no-CloudFront mode)
        self.assertNotIn("ownerEmail", out["item"])        # private field never leaks
        sent_before = len(ses_backends[DEFAULT_ACCOUNT_ID]["ap-south-1"].sent_messages)

        # 2. Bob reports a found bag -> match -> both get e-mailed
        found = self._report(BOB, "found", ["backpack", "bag", "strap"], "Backpack found")
        msgs = ses_backends[DEFAULT_ACCOUNT_ID]["ap-south-1"].sent_messages[sent_before:]
        recipients = sorted(d for m in msgs for d in m.destinations["ToAddresses"])
        self.assertEqual(recipients, ["alice@thapar.edu", "bob@thapar.edu"])
        self.assertIn("possible match", msgs[0].subject)

        # 3. matches endpoint (owner only)
        code, out = call(self.api, ALICE, "GET", f"items/{lost}/matches")
        self.assertEqual(code, 200)
        self.assertEqual(out["matches"][0]["item"]["itemId"], found)
        self.assertGreaterEqual(out["matches"][0]["score"], 0.45)
        self.assertEqual(call(self.api, BOB, "GET", f"items/{lost}/matches")[0], 403)

        # 4. list / search / filters
        self.assertEqual(len(call(self.api, BOB, "GET", "items")[1]["items"]), 2)
        self.assertEqual(len(call(self.api, BOB, "GET", "items", query={"type": "lost"})[1]["items"]), 1)
        self.assertEqual(len(call(self.api, BOB, "GET", "items", query={"q": "strap"})[1]["items"]), 1)
        self.assertEqual(len(call(self.api, BOB, "GET", "items", query={"mine": "1"})[1]["items"]), 1)
        self.assertEqual(len(call(self.api, BOB, "GET", "items", query={"category": "Keys"})[1]["items"]), 0)

        # 5. ownership rules, resolve, stats, delete
        self.assertEqual(call(self.api, BOB, "POST", f"items/{lost}/resolve")[0], 403)
        self.assertEqual(call(self.api, BOB, "DELETE", f"items/{lost}")[0], 403)
        self.assertEqual(call(self.api, ALICE, "POST", f"items/{lost}/resolve")[0], 200)
        self.assertEqual(call(self.api, ALICE, "GET", "stats")[1], {"lost": 0, "found": 1, "resolved": 1})
        self.assertEqual(call(self.api, BOB, "DELETE", f"items/{found}")[0], 200)
        self.assertEqual(call(self.api, BOB, "GET", f"items/{found}")[0], 404)
        keys = [o["Key"] for o in boto3.client("s3").list_objects_v2(Bucket="campusfind-photos-test").get("Contents", [])]
        self.assertNotIn(f"photos/{found}", keys)          # photo removed with the report

    def test_no_photo_report_is_matched_by_text(self):
        code, a = call(self.api, ALICE, "POST", "items", {"type": "lost", "title": "Silver Casio watch", "category": "Jewellery & Watches",
                                                           "location": "Hostel H", "date": TODAY, "description": "silver casio wrist watch"})
        self.assertEqual(code, 201)
        self.assertNotIn("upload", a)
        self.assertTrue(call(self.api, ALICE, "GET", f"items/{a['item']['itemId']}")[1]["item"]["processed"])
        before = len(ses_backends[DEFAULT_ACCOUNT_ID]["ap-south-1"].sent_messages)
        call(self.api, BOB, "POST", "items", {"type": "found", "title": "Casio watch silver", "category": "Jewellery & Watches",
                                               "location": "Hostel H", "date": TODAY, "description": "found a silver casio watch"})
        self.assertEqual(len(ses_backends[DEFAULT_ACCOUNT_ID]["ap-south-1"].sent_messages) - before, 2)

    def test_validation(self):
        good = {"type": "lost", "title": "x", "category": "Bags", "location": "L", "date": TODAY}
        for bad in ({**good, "type": "stolen"}, {**good, "category": "Cars"}, {**good, "title": ""},
                    {**good, "date": "2099-01-01"}, {**good, "date": "not-a-date"},
                    {**good, "contentType": "application/pdf"}, {**good, "title": "t" * 81}):
            self.assertEqual(call(self.api, ALICE, "POST", "items", bad)[0], 400, bad)
        self.assertEqual(call(self.api, ALICE, "GET", "nope")[0], 404)

    def test_processor_survives_rekognition_failure(self):
        class Boom:
            def detect_labels(self, **kw):
                raise RuntimeError("rekognition down")
        code, out = call(self.api, ALICE, "POST", "items", {"type": "lost", "title": "Bag", "category": "Bags", "location": "L",
                                                             "date": TODAY, "contentType": "image/png"})
        item_id = out["item"]["itemId"]
        self.processor.rekognition = lambda: Boom()
        self.processor.handler({"Records": [{"s3": {"object": {"key": f"photos/{item_id}"}}}]}, None)
        item = call(self.api, ALICE, "GET", f"items/{item_id}")[1]["item"]
        self.assertTrue(item["processed"])                 # report is kept, just untagged
        self.assertEqual(item["labels"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

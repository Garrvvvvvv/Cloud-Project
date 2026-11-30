"""Tests for the site deployer (demo users, config.js) and the inline pre-sign-up trigger, using moto.

Run:  python tests/test_deployer_local.py     (needs moto, see test_backend_local.py)
"""
import json
import os
import re
import sys
import textwrap
import unittest
from pathlib import Path

os.environ.update({"AWS_DEFAULT_REGION": "ap-south-1", "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"})
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import boto3  # noqa: E402
from moto import mock_aws  # noqa: E402

PASSWORD = "Demo@Campus2026"
ALICE, BOB = "success+alice@simulator.amazonses.com", "success+bob@simulator.amazonses.com"


@mock_aws
class DeployerTests(unittest.TestCase):
    def setUp(self):
        import deployer
        deployer.s3 = boto3.client("s3")
        deployer.cognito = boto3.client("cognito-idp")
        deployer.SITE_DIR = str(ROOT / "frontend")
        self.d = deployer
        cog = boto3.client("cognito-idp")
        self.pool = cog.create_user_pool(PoolName="t", UsernameAttributes=["email"],
                                         Policies={"PasswordPolicy": {"MinimumLength": 8}})["UserPool"]["Id"]
        self.client = cog.create_user_pool_client(UserPoolId=self.pool, ClientName="web", GenerateSecret=False,
                                                  ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
                                                  )["UserPoolClient"]["ClientId"]
        boto3.client("s3").create_bucket(Bucket="site", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        self.props = {"Region": "ap-south-1", "UserPoolId": self.pool, "ClientId": self.client, "ApiUrl": "https://api.example/prod",
                      "SiteBucket": "site", "DemoEnabled": "true", "DemoPassword": PASSWORD,
                      "DemoEmailA": ALICE, "DemoEmailB": BOB}

    def _config(self):
        body = boto3.client("s3").get_object(Bucket="site", Key="config.js")["Body"].read().decode()
        return json.loads(body.split("=", 1)[1].strip().rstrip(";"))

    def _users(self):
        return sorted(u["Attributes"][0]["Value"] if u["Attributes"][0]["Name"] == "email" else u["Username"]
                      for u in boto3.client("cognito-idp").list_users(UserPoolId=self.pool)["Users"])

    def test_demo_users_created_and_can_sign_in(self):
        self.d.deploy(self.props)
        cfg = self._config()
        self.assertEqual([a["email"] for a in cfg["demoAccounts"]], [ALICE, BOB])
        self.assertEqual(cfg["demoAccounts"][0]["password"], PASSWORD)
        self.assertEqual(cfg["clientId"], self.client)
        cog = boto3.client("cognito-idp")
        for u in cog.list_users(UserPoolId=self.pool)["Users"]:
            self.assertEqual(u["UserStatus"], "CONFIRMED")          # permanent password, no forced change
        for email in (ALICE, BOB):                                  # exactly what the "Sign in as demo" button does
            res = cog.initiate_auth(ClientId=self.client, AuthFlow="USER_PASSWORD_AUTH",
                                    AuthParameters={"USERNAME": email, "PASSWORD": PASSWORD})
            self.assertIn("IdToken", res["AuthenticationResult"])
        names = {a["name"] for a in cfg["demoAccounts"]}
        self.assertEqual(names, {"Demo Alice", "Demo Bob"})

    def test_rerun_is_idempotent_and_updates_password(self):
        self.d.deploy(self.props)
        self.d.deploy({**self.props, "DemoPassword": "Another@Pass2026"})   # stack update
        self.assertEqual(len(boto3.client("cognito-idp").list_users(UserPoolId=self.pool)["Users"]), 2)
        res = boto3.client("cognito-idp").initiate_auth(ClientId=self.client, AuthFlow="USER_PASSWORD_AUTH",
                                                        AuthParameters={"USERNAME": ALICE, "PASSWORD": "Another@Pass2026"})
        self.assertIn("IdToken", res["AuthenticationResult"])

    def test_disabling_removes_users_and_buttons(self):
        self.d.deploy(self.props)
        self.d.deploy({**self.props, "DemoEnabled": "false"})
        self.assertEqual(boto3.client("cognito-idp").list_users(UserPoolId=self.pool)["Users"], [])
        self.assertEqual(self._config()["demoAccounts"], [])
        self.d.deploy({**self.props, "DemoEnabled": "false"})                # deleting twice must not fail

    def test_site_files_published_with_content_types(self):
        self.d.deploy(self.props)
        s3 = boto3.client("s3")
        for key, ctype in (("index.html", "text/html"), ("app.js", "javascript"), ("style.css", "text/css")):
            self.assertIn(ctype, s3.head_object(Bucket="site", Key=key)["ContentType"])


class PreSignUpTrigger(unittest.TestCase):
    """The trigger is inline in template.yaml; extract and run exactly that code."""

    def setUp(self):
        text = (ROOT / "template.yaml").read_text(encoding="utf-8")
        block = re.search(r"ZipFile: \|\n((?:          .*\n)+)", text).group(1)
        self.ns = {}
        exec(textwrap.dedent(block), self.ns)  # noqa: S102 - our own template code

    def _run(self, email, source="PreSignUp_SignUp", domain="thapar.edu"):
        os.environ["ALLOWED_DOMAIN"] = domain
        return self.ns["handler"]({"triggerSource": source, "request": {"userAttributes": {"email": email}}}, None)

    def test_college_address_allowed(self):
        self.assertTrue(self._run("a@thapar.edu"))

    def test_other_domain_rejected_on_self_sign_up(self):
        with self.assertRaisesRegex(Exception, "@thapar.edu"):
            self._run("a@gmail.com")
        with self.assertRaises(Exception):
            self._run("a@thapar.edu.evil.com")

    def test_admin_created_users_bypass_domain(self):
        self.assertTrue(self._run(ALICE, source="PreSignUp_AdminCreateUser"))

    def test_empty_domain_allows_everyone(self):
        self.assertTrue(self._run("a@gmail.com", domain=""))


if __name__ == "__main__":
    unittest.main(verbosity=2)

# CampusFind - Deployment Guide (AWS Console)

Deploys the whole stack into **one AWS region (ap-south-1, Mumbai)** with a single
CloudFormation stack. Time needed: about 20 minutes, plus a few minutes of waiting.

> Status: deployed and verified in ap-south-1 (stack `campusfind`, CREATE_COMPLETE). The site, API
> authorizer, CORS preflight and the `@thapar.edu` sign-up restriction were checked against the live stack.
> Brand-new AWS accounts may not be allowed to create CloudFront distributions yet - see
> **step 3a** for the fallback.

## Cloud services used (summary)

| Service | Cloud concept | Role in CampusFind |
|---------|---------------|--------------------|
| S3 (site bucket) | Object storage / static hosting | Serves the web app files - no web server |
| S3 (photos bucket) | Object storage + events | Private photo store; upload triggers processing |
| CloudFront (optional) | CDN, HTTPS | Edge delivery; needs an AWS-verified account |
| Cognito | Identity as a service | Sign-up, e-mail verification, JWT |
| API Gateway (REST) | Managed API | Routes + Cognito authorizer + throttling + CORS |
| Lambda (api, processor, presignup, deployer) | Serverless / FaaS | All application logic, pay per millisecond |
| DynamoDB | Managed NoSQL | Report records, on-demand capacity, 2 indexes |
| Rekognition | AI as a service | Photo -> labels and dominant colours |
| SES / SNS | Managed messaging | Match e-mails / alarm e-mails |
| CloudWatch | Monitoring | Logs, dashboard, 3 alarms |
| IAM | Access management | One least-privilege role per function |
| CloudFormation / SSM | Infrastructure as code | One template creates all 35 resources |

How one report flows: browser -> Cognito (sign in) -> API Gateway (JWT check) -> Lambda `api` -> DynamoDB;
photo -> S3 (presigned POST) -> S3 event -> Lambda `processor` -> Rekognition -> DynamoDB -> SES e-mails.
See the report (`docs/CampusFind_Project_Report.pdf`) for the full explanation.

## 0. Prerequisites

| Need | Details |
|------|---------|
| AWS account | Signed in to the console. Prefer an IAM user/role over the root user (see Security notes). |
| Region | **Asia Pacific (Mumbai) ap-south-1.** Some new plans lock an account to one region; if the console says "Region unavailable", upgrade the plan and activate advanced features in *AWS Settings > Projects*, then retry. |
| Local tools | Python 3.9+ (only to build the zip). |
| Two e-mail inboxes | One for the sender address, one for the alarm address (they may be the same). |

## 1. Build the code package

```bash
python scripts/package.py          # -> dist/campusfind.zip
```

The zip holds the Lambda code at its root and the static website under `site/`.

## 2. Create the artifacts bucket

1. Console > **S3** > **Create bucket** (region ap-south-1).
2. Name: `campusfind-artifacts-<your-account-id>` (must be globally unique).
3. Leave *Block all public access* **on**. Create the bucket.
4. Open the bucket > **Upload** > add `dist/campusfind.zip` **and** `template.yaml` > Upload.

## 3. Create the CloudFormation stack

1. Console > **CloudFormation** > **Create stack** > *With new resources*.
2. *Choose an existing template* > *Amazon S3 URL*, paste the object URL of `template.yaml`
   (S3 > the object > **Object URL**), or choose *Upload a template file*.
3. Stack name: `campusfind`.
4. Parameters:

| Parameter | Value |
|-----------|-------|
| ArtifactBucket | the bucket from step 2 |
| ArtifactKey | `campusfind.zip` |
| SenderEmail | address that sends match e-mails (becomes an SES identity) |
| AlarmEmail | address that receives CloudWatch alarm e-mails |
| AllowedEmailDomain | `thapar.edu` (empty = anyone can sign up) |
| CreateSesIdentity | `true`, or `false` if SenderEmail is already verified in SES in this region |
| DeployVersion | `1` |
| UseCloudFront | `true` (default). Use `false` if CloudFront is blocked on your account (see 3a) |
| EnableDemoAccounts | `false` (default). `true` creates two shared demo users and a one-click demo sign-in on the login page (see 5b) |
| DemoPassword | Password of the demo users (default `Demo@Campus2026`; shown to every visitor while demo accounts are on) |
| DemoEmailA / DemoEmailB | Login e-mails of the demo users. Defaults are SES mailbox-simulator addresses (`success+alice@simulator.amazonses.com`), which SES accepts in sandbox mode |

5. On the last page tick **"I acknowledge that AWS CloudFormation might create IAM resources"**
   and create the stack.
6. Wait for **CREATE_COMPLETE** (about 5-10 minutes; CloudFront is the slow part).
7. Open the **Outputs** tab. You need `SiteUrl`.

### 3a. If CloudFront is blocked (new accounts)

If the stack rolls back with `Distribution CREATE_FAILED ... Your account must be verified before you can add
new CloudFront resources`, AWS has not enabled CloudFront for the account yet (a new-account safeguard). Either
open an AWS Support case to get the account verified, **or** deploy the fallback:

1. Delete the failed stack (a stack in `ROLLBACK_COMPLETE` cannot be reused).
2. Create it again with **`UseCloudFront = false`**.

Differences in fallback mode: the site is served by **S3 static website hosting** (public read, plain **HTTP**, URL
`http://campusfind-site-<account>-<region>.s3-website.<region>.amazonaws.com`), and photos stay private and are shown
through short-lived presigned URLs created by the API Lambda. Everything else (Cognito, API Gateway, Lambda,
DynamoDB, Rekognition, SES, CloudWatch) is identical. Switch back with a stack update once CloudFront is enabled.

## 4. Verify e-mail (needed once)

Two e-mails arrive within a minute. **Click the link in both:**

1. **Amazon SES** "Verify your email address" - sent to `SenderEmail`.
2. **Amazon SNS** "Subscription confirmation" - sent to `AlarmEmail`.

**SES sandbox:** new accounts can only send to *verified* addresses. For a demo, verify every
address that will receive match e-mails: SES > *Identities* > *Create identity* > *Email address*,
then click the link they receive. To send to anyone, request production access (SES > *Account
dashboard* > *Request production access*).

## 5. Test the application

1. Open `SiteUrl`. Sign up with an address allowed by `AllowedEmailDomain`. Cognito e-mails a
   6-digit code; enter it, then sign in.
2. **Report** > *I lost something* > title "Black backpack", category *Bags*, a location, today's
   date, upload a photo of a bag.
3. Open **My reports**. After a few seconds the badge changes from *Analysing photo...* to *lost*
   and Rekognition tags appear (e.g. `backpack`, `bag`).
4. Sign out, sign up a **second** (verified) user and report *I found something* with a similar
   photo, same category/place and a close date.
5. Both users get a "possible match" e-mail, and *My reports > the item* shows the match with a score.

### 5b. Demo accounts (one-click sign-in for presentations)

With `EnableDemoAccounts=true` the deployer Lambda creates two Cognito users (**Demo Alice** and **Demo Bob**) with permanent
passwords and writes them into `config.js`. The login page then shows **"Sign in as Demo Alice / Demo Bob"** buttons - no
sign-up, no e-mail code. Typical demo: sign in as Alice, report a *lost* bag with a photo, sign out, sign in as Bob, report a
*found* bag, then open Alice's report to show the match.

* Admin-created users skip the `@thapar.edu` sign-up rule (the pre-sign-up Lambda trusts `PreSignUp_AdminCreateUser`).
* **Security:** the demo password is public (it is in `config.js`) and anyone can use these accounts. Enable them for the demo,
  then update the stack with `EnableDemoAccounts=false`: the deployer deletes both users and removes the buttons.
* Match e-mails for the default demo addresses go to the SES mailbox simulator (accepted, never delivered to an inbox). To read
  the e-mails, set `DemoEmailA/B` to addresses you have verified in SES.
* Live smoke test of the deployed stack (signs in as both demo users, uploads a photo, checks Rekognition tags, matching,
  privacy, then cleans up): `python tests/e2e_live.py <SiteUrl>`.

### 5a. Quick checks from a terminal (no login needed)

Replace `SITE` and `API` with the stack outputs `SiteUrl` and `ApiUrl`.

```bash
curl -s -o /dev/null -w "%{http_code}
" "$SITE/"            # 200  -> site is published
curl -s "$SITE/config.js"                                      # real Cognito + API ids were injected
curl -s -o /dev/null -w "%{http_code}
" "$API/items"         # 401  -> API requires a Cognito token
curl -s -i -X OPTIONS -H "Origin: http://x" -H "Access-Control-Request-Method: GET" "$API/items" | head -8   # CORS headers present
```

Domain restriction (replace `CLIENT_ID` with `UserPoolClientId`); a non-college address must be rejected:

```bash
curl -s -X POST https://cognito-idp.ap-south-1.amazonaws.com/   -H "Content-Type: application/x-amz-json-1.1"   -H "X-Amz-Target: AWSCognitoIdentityProviderService.SignUp"   -d '{"ClientId":"CLIENT_ID","Username":"probe@example.com","Password":"Probe1234x","UserAttributes":[{"Name":"email","Value":"probe@example.com"}]}'
# -> "PreSignUp failed with error Please sign up with your @thapar.edu email address."
```

## 6. Where to look (for the demo)

| Concept | Console location |
|---------|------------------|
| Static site + CDN | S3 `campusfind-site-*`; CloudFront distribution "CampusFind" (or S3 website endpoint in fallback mode) |
| Photos | S3 `campusfind-photos-*` (private; via CloudFront, or presigned URLs in fallback mode) |
| REST API | API Gateway > `campusfind-api` > stage `prod` |
| Functions | Lambda > `campusfind-api`, `campusfind-processor` |
| NoSQL data | DynamoDB > `campusfind-items` (indexes `type-index`, `owner-index`) |
| Auth | Cognito > User pools > `campusfind-users` |
| AI tagging | Rekognition (called by the processor Lambda) |
| Notifications | SES (match e-mails), SNS topic `campusfind-alarms` |
| Monitoring | CloudWatch > Dashboards > **CampusFind**; Alarms `campusfind-*`; Log groups `/aws/lambda/campusfind-*` |
| Least privilege | IAM > Roles > stack roles (each Lambda has only the actions it needs) |

## 7. Updating the code

1. `python scripts/package.py v2` -> `dist/campusfind-v2.zip`, upload it to the artifacts bucket.
2. CloudFormation > stack > **Update** > *Use existing template* > set `ArtifactKey=campusfind-v2.zip`
   and bump `DeployVersion` (re-publishes the website).

## 8. Teardown (stop all cost)

1. CloudFormation > delete the `campusfind` stack. The deployer Lambda empties both buckets first.
2. Empty and delete the artifacts bucket manually.
3. SES identities created by the stack are removed with it.

## 9. Troubleshooting

| Symptom | Cause / fix |
|---------|-------------|
| "Region ... unavailable" in the console | Account plan limited to another region. Upgrade and activate advanced features in AWS Settings. |
| `Distribution CREATE_FAILED`: "account must be verified" | CloudFront not enabled on a new account. Use `UseCloudFront=false` (step 3a) or ask AWS Support. |
| S3 console redirects to "Complete your account setup" | The account registration/plan is incomplete. Finish it in AWS Settings / Billing, then retry. |
| Console says "Page restricted" / sign-in selector loops | Use one signed-in account per browser profile and keep that console tab open. |
| Stack fails on `SesSenderIdentity` "already exists" | The address is already an SES identity here. Re-create the stack with `CreateSesIdentity=false`. |
| Stack fails with "explicit deny in a service control policy" | Your AWS Organization blocks that service/action. Ask the org admin or use an account without that SCP. |
| `ROLLBACK` on `SiteDeployment` | Open CloudWatch log group `/aws/lambda/campusfind-deployer`; usually a wrong `ArtifactKey`. |
| Demo buttons do not appear | The stack was created/updated with `EnableDemoAccounts=false`, or `config.js` is cached: update with `true` and hard-refresh. |
| Sign-up says "Please sign up with your @thapar.edu email" | Domain restriction (`AllowedEmailDomain`). Use an allowed address or set the parameter empty. |
| No match e-mail | SES sandbox: recipient not verified. Check `/aws/lambda/campusfind-processor` logs for "SES send failed". |
| Photo stays "Analysing photo..." | Check the processor logs; confirm Rekognition is available in the region and the upload (S3 POST) succeeded. |
| Browser shows CORS error on upload | Check the photos bucket CORS rule exists (created by the template). |

## 10. Security notes

* Do not run day-to-day work as the **root user**. Create an IAM user (or use IAM Identity Center) and enable MFA.
* Buckets block all public access; CloudFront uses Origin Access Control; photos upload through short-lived presigned POST (5 MB limit, image types only).
* The API requires a Cognito ID token on every call; owner e-mails are never returned to other users.

## 11. Cost (Free Tier)

All services are pay-per-use. Lambda, API Gateway, DynamoDB (on-demand), S3, CloudFront, Cognito and CloudWatch are
free or near-free at demo scale. Rekognition has a 12-month free tier (5,000 images/month). Delete the stack after the
demo to avoid any residual cost, and set a billing alarm in *Billing > Budgets*.

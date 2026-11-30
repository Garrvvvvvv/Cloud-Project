# CampusFind

**A serverless cloud-based Lost & Found system with automated image tagging and matching on AWS.**
UCS531 Cloud Computing semester project - Team *Commit & Regret*, Thapar Institute of Engineering and Technology.

Users sign in, report a lost or found item with a photo, and CampusFind tags the photo with
Amazon Rekognition, matches it against open reports of the opposite type, and e-mails the likely owner/finder.

## Architecture

```mermaid
flowchart LR
  U[User browser] -->|HTTPS| CF[CloudFront]
  CF --> S3S[(S3 site)]
  CF -->|/photos/*| S3P[(S3 photos)]
  U -->|sign up / in| COG[Cognito User Pool]
  U -->|REST + JWT| APIGW[API Gateway]
  APIGW --> API[Lambda: api]
  API --> DDB[(DynamoDB items)]
  API -->|presigned POST| U
  U -->|photo upload| S3P
  S3P -->|ObjectCreated| PROC[Lambda: processor]
  API -.->|no photo: async invoke| PROC
  PROC --> REK[Rekognition DetectLabels]
  PROC --> DDB
  PROC --> SES[SES e-mail]
  CW[CloudWatch logs, dashboard, alarms] --> SNS[SNS alarm topic]
```

| Layer | Service | Role |
|-------|---------|------|
| Delivery | S3 + CloudFront (OAC) | Static SPA and private photo delivery |
| Identity | Cognito | Sign-up with e-mail verification, JWT, domain restriction (pre-sign-up Lambda) |
| API | API Gateway (REST) + Lambda | Authenticated CRUD, search, presigned upload |
| Data | DynamoDB (on-demand, 2 GSIs) | Reports and tags |
| AI | Rekognition | Labels + dominant colours for each photo |
| Matching | Lambda `processor` | Scores label / text / category / location / date similarity |
| Notify | SES | Match e-mails to both parties |
| Ops | CloudWatch + SNS + IAM | Logs, dashboard, alarms, least-privilege roles |

Cloud concepts shown: SaaS delivery, serverless (FaaS), object + NoSQL storage, managed AI,
IAM, auto-scaling, pay-per-use, monitoring.

## Matching score

`score = 0.35*labels + 0.15*text + 0.20*category + 0.15*location + 0.15*date` (without photos the text weight becomes 0.50).
A pair needs some label/text similarity and a score of at least **0.45**. A found date more than a day before the
lost date is rejected. See `backend/matching.py` and `tests/test_matching.py`.

## Repository layout

```
template.yaml        CloudFormation stack (all AWS resources)
backend/             Lambda code (api, processor, deployer, matching, common)
frontend/            Static single-page app (no build step)
scripts/package.py   Builds dist/campusfind.zip
tests/               Unit tests for the matcher
docs/DEPLOYMENT.md   Step-by-step AWS console deployment guide
```

## Quick start

```bash
python -I tests/test_matching.py     # unit tests
pip install "moto[dynamodb,s3,ses,ssm,rekognition]" boto3
python tests/test_backend_local.py   # real Lambda handlers vs simulated AWS (full report->match->email flow)
python tests/test_deployer_local.py  # demo users, config.js, pre-sign-up rule (needs: pip install "moto[cognitoidp]")
node tests/test_login_ui.js          # login page + demo buttons in a simulated browser (needs: npm i jsdom)
python tests/e2e_live.py <SiteUrl>   # smoke test of the DEPLOYED stack using the demo accounts
python scripts/package.py            # build dist/campusfind.zip
```

Then follow **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** to deploy through the AWS console.

Set `EnableDemoAccounts=true` to get two shared demo users and one-click "Sign in as Demo Alice / Demo Bob" buttons on the login page (for presentations; see the guide, step 5b).

The template has a `UseCloudFront` parameter (default `true`). Set it to `false` on accounts where CloudFront is not enabled yet; the site is then served from S3 static website hosting and photos via presigned URLs.

## Team

Garv Noor Sandha (1024170189) and Manya Gupta (1024170192) - Lab L430, Tuesday 8:00 AM. Faculty advisor: Ishani Rana.

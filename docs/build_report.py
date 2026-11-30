"""Builds the project report (PDF + editable DOCX) from one content definition.

    python docs/make_diagram.py     # architecture.png
    python docs/build_report.py     # docs/CampusFind_Project_Report.pdf / .docx
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = "https://github.com/Garrvvvvvv/Cloud-Project"

TITLE = "CampusFind: A Serverless Cloud-Based Lost & Found System with Automated Image Tagging and Matching on AWS"
SUBTITLE = "UCS531 Cloud Computing - Semester Project Report"
TEAM = ("Team Commit & Regret  |  Garv Noor Sandha (1024170189), Manya Gupta (1024170192)  |  "
        "Lab L430, Tuesday 8:00 AM  |  Faculty advisor: Ishani Rana  |  "
        "Thapar Institute of Engineering and Technology, Patiala")

# Block types: h1, p, bullets, table(header, rows, widths-in-percent), img(path, caption)
BLOCKS = [
    ("h1", "1. Problem and objective"),
    ("p", "Lost items on campus are announced in scattered chat groups and on notice boards. Those posts are hard to "
          "search, easy to miss and are never matched with the person who found the item. The objective was to build a cloud "
          "application where a user reports a lost or found item with a photo, the cloud analyses the photo, compares "
          "it with open reports of the opposite type and e-mails the likely owner or finder - using only managed, "
          "pay-per-use AWS services so that no server has to be administered."),

    ("h1", "2. Solution overview"),
    ("bullets", [
        "<b>Sign in:</b> a user signs up with a college e-mail and verifies it with a code (Amazon Cognito).",
        "<b>Report:</b> the web app sends the report to a REST API (API Gateway + Lambda) and uploads the photo directly to a private S3 bucket.",
        "<b>Tag:</b> the upload fires an S3 event; a Lambda function calls Amazon Rekognition, which returns descriptive labels (e.g. backpack, bag) and dominant colours.",
        "<b>Match:</b> the same function scores the new report against open reports of the opposite type (labels, text, category, place, date).",
        "<b>Notify:</b> for every match above the threshold both people receive an e-mail through Amazon SES. Everything is stored in DynamoDB.",
    ]),

    ("h1", "3. Architecture"),
    ("img", "architecture.png", "Fig. 1: CampusFind architecture on AWS (region ap-south-1, Mumbai). Numbers show the order of a report."),

    ("h1", "4. How the cloud is used - service by service"),
    ("table",
     ["AWS service", "Cloud role", "What it does in CampusFind"],
     [
         ["Amazon S3 (site bucket)", "Object storage, static hosting", "Holds the HTML/CSS/JS of the single-page web app; no web server."],
         ["Amazon S3 (photos bucket)", "Object storage, events", "Stores uploaded photos privately. The browser uploads straight to S3 with a short-lived presigned POST (5 MB limit, JPEG/PNG/WebP only). Each upload triggers the processor Lambda."],
         ["Amazon CloudFront", "CDN, HTTPS", "Designed as the delivery layer (private buckets via Origin Access Control). In the final deployment it is switched off, because new AWS accounts must be verified by AWS Support before CloudFront can be created (see section 9)."],
         ["Amazon Cognito", "Identity as a service", "User sign-up, e-mail verification, password policy and JWT tokens. A pre-sign-up Lambda only accepts the college domain. Optional shared demo users give one-click sign-in for presentations."],
         ["Amazon API Gateway (REST)", "Managed API front door", "Exposes /items, /items/{id}, /matches, /resolve, /stats; Cognito authorizer rejects calls without a valid token; throttling 20 req/s (burst 40); CORS."],
         ["AWS Lambda (4 functions)", "Serverless compute (FaaS)", "api (CRUD, search, presigned upload), processor (tag, match, notify), presignup (domain check), deployer (publishes the site). Python 3.12 on arm64; billed per millisecond; scales automatically."],
         ["Amazon DynamoDB", "Managed NoSQL", "Table campusfind-items in on-demand mode with two global secondary indexes (by type, by owner) for fast lookup of open reports."],
         ["Amazon Rekognition", "AI as a service", "DetectLabels (up to 15 labels, confidence 70 or more) and dominant colours turn each photo into searchable tags - no model training or GPU needed."],
         ["Amazon SES / SNS", "Managed messaging", "SES sends the match e-mails. SNS delivers CloudWatch alarm e-mails to the team."],
         ["Amazon CloudWatch", "Monitoring", "Log groups for every function (14-day retention), a CampusFind dashboard, and 3 alarms (Lambda errors for api and processor, API 5xx)."],
         ["AWS IAM", "Access management", "One role per Lambda with only the actions it needs (e.g. the processor can read photos and send mail but cannot delete anything)."],
         ["AWS CloudFormation, SSM", "Infrastructure as code", "One template creates all 35 resources repeatably; an SSM parameter stores the site URL used in e-mails."],
     ],
     [21, 19, 60]),

    ("h1", "5. Cloud computing concepts demonstrated"),
    ("table",
     ["Concept", "Where it appears"],
     [
         ["SaaS delivery model", "End users use CampusFind in a browser; the team operates it as a service and users install nothing."],
         ["Serverless computing (FaaS)", "All logic runs in Lambda; no virtual machine is created, patched or paid for while idle."],
         ["Object and NoSQL storage", "Photos in S3 (object storage); report records in DynamoDB (key-value / document store)."],
         ["Managed AI services", "Rekognition provides image analysis through an API call."],
         ["Identity and access management", "Cognito for users, IAM roles for services; shared-responsibility model: AWS secures the platform, the team secures configuration and data."],
         ["Elasticity and auto-scaling", "Lambda, API Gateway, S3 and on-demand DynamoDB scale with traffic without configuration."],
         ["Pay-per-use billing", "Every service bills per request or per GB; an idle system costs almost nothing and fits the Free Tier."],
         ["Event-driven architecture", "An S3 upload event starts the processing pipeline without polling."],
         ["Monitoring and automation", "CloudWatch logs, dashboard and alarms; deployment fully automated with CloudFormation."],
     ],
     [28, 72]),

    ("h1", "6. Life of one report in the cloud"),
    ("table",
     ["Step", "What happens", "Cloud service and concept"],
     [
         ["1", "User opens the site; the browser downloads the static files", "S3 static hosting (storage as a web server)"],
         ["2", "User signs in and receives a signed JWT", "Cognito (identity as a service)"],
         ["3", "Browser sends POST /items with the JWT; the token is checked before any code runs", "API Gateway authorizer (managed API, security at the edge)"],
         ["4", "Report saved; the API returns a presigned upload form valid for 5 minutes", "Lambda (FaaS) + DynamoDB (NoSQL) + IAM role"],
         ["5", "Browser uploads the photo directly to the bucket, bypassing the servers", "S3 presigned POST (scalable object storage)"],
         ["6", "The upload event starts the processor function automatically", "S3 event notification (event-driven design)"],
         ["7", "Photo analysed; labels and colours saved to the report", "Rekognition (AI as a service) + DynamoDB"],
         ["8", "Report scored against opposite-type reports; matches e-mailed to both users", "Lambda + SES (managed e-mail)"],
         ["9", "Every call is logged; errors raise an alarm e-mail", "CloudWatch + SNS (monitoring)"],
     ],
     [8, 52, 40]),

    ("h1", "7. How it was deployed on AWS"),
    ("p", "Everything runs in one AWS account in the Asia Pacific (Mumbai) region ap-south-1 and was created from the AWS "
          "Management Console. The complete step-by-step guide is in docs/DEPLOYMENT.md of the repository."),
    ("bullets", [
        "<b>Package:</b> scripts/package.py builds one zip holding the Lambda code and the static site.",
        "<b>Artifacts bucket:</b> an S3 bucket (campusfind-artifacts-&lt;account-id&gt;) receives the zip and template.yaml.",
        "<b>Stack:</b> CloudFormation creates the stack from template.yaml with parameters ArtifactBucket, ArtifactKey, SenderEmail, AlarmEmail, AllowedEmailDomain, CreateSesIdentity and UseCloudFront.",
        "<b>Resources created (35):</b> DynamoDB table, two S3 buckets and event notification, Cognito user pool and client, IAM roles, four Lambda functions, REST API with authorizer, SNS topic, three alarms, dashboard and SES identity.",
        "<b>Site publishing:</b> a custom-resource Lambda copies the web app to S3 and writes config.js with the real Cognito and API IDs, so no manual editing is needed.",
        "<b>Verification:</b> the sender address is verified in SES and the alarm subscription is confirmed in SNS (one e-mail link each). The site URL is the stack output SiteUrl.",
        "<b>Clean-up:</b> deleting the stack removes every resource; the deployer function empties both buckets first.",
    ]),

    ("h1", "8. Matching logic and security"),
    ("p", "A match score between 0 and 1 is computed as 0.35 x label similarity + 0.15 x text similarity + 0.20 x category "
          "+ 0.15 x location + 0.15 x date proximity (without a photo the text weight becomes 0.50). A pair needs some "
          "label or text similarity and a score of at least 0.45; a found date more than a day before the lost date is "
          "rejected. Security: private buckets with Block Public Access, presigned uploads with size and type limits, "
          "JWT-protected API, least-privilege IAM, owner e-mails never returned to other users, and sign-up limited to the "
          "college domain."),

    ("h1", "9. Testing, results and challenges"),
    ("table",
     ["Test", "Result"],
     [
         ["6 unit tests of the matching logic (same item matches, different items and found-before-lost do not)", "Passed"],
         ["12 backend tests running the real api, processor and deployer code against simulated AWS: report, photo upload, tagging, match, e-mail to both users, search, ownership rules, validation, Rekognition failure, demo users, sign-up rule", "Passed (found and fixed a DynamoDB reserved-word bug)"],
         ["14 checks of the login page and demo buttons in a simulated browser", "Passed"],
         ["CloudFormation template validation (cfn-lint)", "Passed, no errors"],
         ["Stack creation in ap-south-1", "CREATE_COMPLETE (35 resources)"],
         ["Web app reachable over HTTP; config.js generated with real IDs", "HTTP 200, verified"],
         ["API call without a token", "Rejected with 401"],
         ["CORS pre-flight from the browser", "Allowed"],
         ["Sign-up with a non-college e-mail", "Rejected by the pre-sign-up Lambda"],
         ["Live end-to-end test on the deployed stack with the two demo accounts: sign in, photo upload to S3, Rekognition tags (bag, handbag, black), match score 0.97, privacy and ownership checks, clean-up", "Passed"],
         ["Match e-mail delivered to a real inbox", "Pending: SES sender address must be verified (one e-mail link)"],
     ],
     [72, 28]),
    ("p", "<b>Challenges and lessons.</b> (1) A new account was first restricted to one region; the plan had to be upgraded "
          "to use Mumbai. (2) CloudFront creation failed with an account-verification error and the stack rolled back, so "
          "the template got a UseCloudFront switch: the final deployment serves the site from S3 static website hosting "
          "(plain HTTP, public read for the static files only) and shows photos through presigned URLs; CloudFront remains "
          "the default for verified accounts. (3) SES starts in sandbox mode, so every recipient address must be verified. "
          "(4) A failed stack must be deleted before it can be re-created. These are practical examples of shared "
          "responsibility, service quotas and infrastructure as code."),

    ("h1", "10. Cost, limitations and conclusion"),
    ("p", "All services are pay-per-use and a demo-sized workload is expected to stay inside the AWS Free Tier (the "
          "Rekognition free tier lasts 12 months); deleting the stack stops all cost. Limitations: HTTP-only site until CloudFront is enabled, SES "
          "sandbox, label-based matching only. Future work: CloudFront with a custom HTTPS domain, SES production "
          "access, image-embedding similarity and a mobile push channel. CampusFind shows that a complete, secure, "
          "auto-scaling web application with managed AI can be built and deployed purely from cloud services, with no server to manage."),
    ("p", f"Source code, template and deployment guide: {REPO}"),
]


# ------------------------------------------------------------------ PDF ----
def build_pdf(path):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (Image, ListFlowable, ListItem, Paragraph, SimpleDocTemplate,
                                    Spacer, Table, TableStyle)

    teal = colors.HexColor("#0f766e")
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=10.6, leading=14, alignment=TA_LEFT, spaceAfter=3)
    h1 = ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=12.5, leading=15, textColor=teal,
                        spaceBefore=9, spaceAfter=3, keepWithNext=1)
    title = ParagraphStyle("title", parent=body, fontName="Helvetica-Bold", fontSize=16, leading=20, spaceAfter=2)
    sub = ParagraphStyle("sub", parent=body, fontSize=11, textColor=teal, fontName="Helvetica-Bold", spaceAfter=2)
    team = ParagraphStyle("team", parent=body, fontSize=8.8, leading=11.4, textColor=colors.HexColor("#44585b"), spaceAfter=5)
    cell = ParagraphStyle("cell", parent=body, fontSize=9, leading=11.2, spaceAfter=0)
    cellh = ParagraphStyle("cellh", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    cap = ParagraphStyle("cap", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#44585b"), alignment=1)

    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=17 * mm, rightMargin=17 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm, title="CampusFind Project Report",
                            author="Team Commit & Regret")
    width = A4[0] - 34 * mm
    flow = [Paragraph(TITLE.replace("&", "&amp;"), title), Paragraph(SUBTITLE, sub),
            Paragraph(TEAM.replace("&", "&amp;"), team)]

    for b in BLOCKS:
        kind = b[0]
        if kind == "h1":
            flow.append(Paragraph(b[1], h1))
        elif kind == "p":
            flow.append(Paragraph(b[1], body))
        elif kind == "bullets":
            flow.append(ListFlowable([ListItem(Paragraph(t, body), leftIndent=10) for t in b[1]],
                                     bulletType="bullet", start="-", leftIndent=10, bulletFontSize=8))
        elif kind == "img":
            from PIL import Image as PILImage
            w, h = PILImage.open(HERE / b[1]).size
            iw = width * 0.92
            flow += [Image(str(HERE / b[1]), width=iw, height=iw * h / w), Paragraph(b[2], cap)]
        elif kind == "table":
            _, head, rows, pct = b
            data = [[Paragraph(x, cellh) for x in head]] + [[Paragraph(c, cell) for c in r] for r in rows]
            t = Table(data, colWidths=[width * p / 100 for p in pct], repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), teal),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef6f4")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b9cfcb")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]))
            flow += [t, Spacer(1, 3)]

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#5b6b68"))
        canvas.drawString(17 * mm, 8 * mm, "Team Commit & Regret | UCS531 Cloud Computing | CampusFind project report")
        canvas.drawRightString(A4[0] - 17 * mm, 8 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(flow, onFirstPage=footer, onLaterPages=footer)


# ----------------------------------------------------------------- DOCX ----
def build_docx(path):
    import re

    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    teal = RGBColor(0x0F, 0x76, 0x6E)
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(1.7)
    sec.top_margin = sec.bottom_margin = Cm(1.5)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.paragraph_format.space_after = Pt(3)

    def runs(par, text, size=None, color=None):
        text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
        for part in re.split(r"(<b>.*?</b>)", text):
            if not part:
                continue
            bold = part.startswith("<b>")
            r = par.add_run(re.sub(r"</?b>", "", part))
            r.bold = bold
            if size:
                r.font.size = Pt(size)
            if color:
                r.font.color.rgb = color

    def shade(cell, hex_fill):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hex_fill)
        tcPr.append(shd)

    p = doc.add_paragraph()
    r = p.add_run(TITLE)
    r.bold, r.font.size = True, Pt(15)
    p = doc.add_paragraph()
    r = p.add_run(SUBTITLE)
    r.bold, r.font.size, r.font.color.rgb = True, Pt(10.5), teal
    p = doc.add_paragraph()
    r = p.add_run(TEAM)
    r.font.size, r.font.color.rgb = Pt(8.5), RGBColor(0x44, 0x58, 0x5B)

    for b in BLOCKS:
        kind = b[0]
        if kind == "h1":
            p = doc.add_paragraph()
            p.paragraph_format.space_before, p.paragraph_format.keep_with_next = Pt(7), True
            r = p.add_run(b[1])
            r.bold, r.font.size, r.font.color.rgb = True, Pt(11.5), teal
        elif kind == "p":
            runs(doc.add_paragraph(), b[1])
        elif kind == "bullets":
            for t in b[1]:
                runs(doc.add_paragraph(style="List Bullet"), t)
        elif kind == "img":
            doc.add_picture(str(HERE / b[1]), width=Cm(16))
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            c = doc.add_paragraph()
            c.alignment = WD_ALIGN_PARAGRAPH.CENTER
            runs(c, b[2], size=9)
        elif kind == "table":
            _, head, rows, pct = b
            t = doc.add_table(rows=1, cols=len(head))
            t.style = "Table Grid"
            t.autofit = False
            total = 17.6
            for i, h in enumerate(head):
                c = t.rows[0].cells[i]
                c.width = Cm(total * pct[i] / 100)
                shade(c, "0F766E")
                c.paragraphs[0].text = ""
                runs(c.paragraphs[0], h, size=9, color=RGBColor(255, 255, 255))
                c.paragraphs[0].runs[0].bold = True
            for ri, row in enumerate(rows):
                cells = t.add_row().cells
                for i, val in enumerate(row):
                    cells[i].width = Cm(total * pct[i] / 100)
                    if ri % 2:
                        shade(cells[i], "EEF6F4")
                    cells[i].paragraphs[0].paragraph_format.space_after = Pt(0)
                    runs(cells[i].paragraphs[0], val, size=9)
            doc.add_paragraph().paragraph_format.space_after = Pt(0)
    doc.save(str(path))


if __name__ == "__main__":
    build_pdf(HERE / "CampusFind_Project_Report.pdf")
    build_docx(HERE / "CampusFind_Project_Report.docx")
    import pymupdf
    n = len(pymupdf.open(HERE / "CampusFind_Project_Report.pdf"))
    print("PDF pages:", n)

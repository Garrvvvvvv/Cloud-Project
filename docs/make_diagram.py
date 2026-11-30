"""Draws docs/architecture.png (used in the report). Run: python docs/make_diagram.py"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = Path(__file__).resolve().parent / "architecture.png"
fig, ax = plt.subplots(figsize=(10, 5.4), dpi=200)
ax.set_xlim(0, 100)
ax.set_ylim(-1, 55)
ax.axis("off")

FILL = {"edge": "#e3f3ef", "data": "#fdf1d8", "ai": "#ebe5fa", "ops": "#e6edf7", "user": "#ffffff"}
LINE = "#0f766e"
INK = "#14201e"


def box(x, y, w, h, title, sub="", kind="edge"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.25,rounding_size=1.2",
                                fc=FILL[kind], ec="#33474a", lw=1))
    ax.text(x + w / 2, y + h / 2 + (1.3 if sub else 0), title, ha="center", va="center",
            fontsize=8.5 if sub else 7.0, fontweight="bold", color=INK)
    if sub:
        ax.text(x + w / 2, y + h / 2 - 1.9, sub, ha="center", va="center", fontsize=6.6, color="#44585b")


def arrow(x1, y1, x2, y2, label="", lx=None, ly=None):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle="-|>", color=LINE, lw=1.3, shrinkA=0, shrinkB=0))
    if label:
        ax.text((x1 + x2) / 2 if lx is None else lx, (y1 + y2) / 2 + 1 if ly is None else ly,
                label, ha="center", va="bottom", fontsize=6.6, color=INK)


# columns: user | edge+auth | compute+storage | data+ai+notify
box(1, 22, 14, 10, "User", "web browser", "user")
box(22, 40, 18, 9, "S3 (site)", "static web app\n(CloudFront optional)")
box(22, 24, 18, 9, "Cognito", "sign-up, e-mail code, JWT")
box(22, 8, 18, 9, "API Gateway", "REST + Cognito authorizer")
box(48, 40, 17, 9, "Lambda: processor", "tag, match, notify")
box(48, 24, 17, 9, "S3 (photos)", "private object store", "data")
box(48, 8, 17, 9, "Lambda: api", "CRUD, search,\npresigned upload")
box(75, 40, 22, 9, "SES", "match e-mails", "ai")
box(75, 24, 22, 9, "Rekognition", "DetectLabels + colours", "ai")
box(75, 8, 22, 9, "DynamoDB", "items table + 2 GSIs", "data")
box(22, 0, 75, 4.2, "CloudWatch logs / dashboard / alarms -> SNS   |   IAM least-privilege roles   |   CloudFormation (IaC)", "", "ops")

arrow(15, 31, 22, 44, "1 load app", lx=16.5, ly=40)
arrow(15, 27, 22, 28.5, "2 sign in", lx=18.5, ly=29.3)
arrow(15, 23, 22, 13, "3 REST + JWT", lx=14.5, ly=15.5)
arrow(40, 12.5, 48, 12.5, "proxy", ly=13.2)
arrow(65, 12.5, 75, 12.5, "read / write", ly=13.2)
arrow(56.5, 17, 56.5, 24, "presigned POST upload", lx=64.5, ly=19.3)
arrow(56.5, 33, 56.5, 40, "4 S3 event", lx=62, ly=35.2)
arrow(65, 44.5, 75, 44.5, "5 e-mail", ly=45.2)
arrow(65, 41.2, 75, 31, "labels", lx=72.3, ly=37.5)
# processor -> DynamoDB (save tags), routed through the gap between columns
ax.plot([65, 70], [39.3, 39.3], color=LINE, lw=1.3)
ax.plot([70, 70], [39.3, 14.5], color=LINE, lw=1.3)
ax.annotate("", xy=(75, 14.5), xytext=(70, 14.5),
            arrowprops=dict(arrowstyle="-|>", color=LINE, lw=1.3, shrinkA=0, shrinkB=0))
ax.text(68.6, 27, "save tags", rotation=90, ha="center", va="center", fontsize=6.6, color=INK)

ax.text(50, 52.5, "CampusFind - serverless architecture on AWS (ap-south-1)", ha="center",
        fontsize=10, fontweight="bold", color=INK)
fig.savefig(OUT, bbox_inches="tight", facecolor="white")
print("wrote", OUT)

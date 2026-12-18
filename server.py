import base64
import csv
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import uuid
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import crm
import ego
import rehearsal
import first_run
from adapters import extract
from analysis import map_fields

ROOT, DATA = crm.ROOT, crm.DATA
PORT = int(os.getenv("CAREER_PORT", "8765"))
HOST = f"127.0.0.1:{PORT}"


def backup(db):
    target = DATA.parent / "backups" / uuid.uuid4().hex[:10]
    target.mkdir(parents=True, mode=0o700)
    for name in [
        "candidate.json",
        "resumes.json",
        "settings.json",
        "companies.json",
        *(
            ["greeting_examples.json"]
            if (DATA / "greeting_examples.json").exists()
            else []
        ),
        "resumes",
        "inbox",
    ]:
        src = DATA / name
        (shutil.copytree if src.is_dir() else shutil.copy2)(src, target / name)
    with closing(sqlite3.connect(target / "career.sqlite")) as dest:
        db.backup(dest)
    (target / "checksums.json").write_text(
        crm.dump(
            {
                str(f.relative_to(target)): crm.sha(f.read_bytes())
                for f in target.rglob("*")
                if f.is_file()
            }
        )
    )
    return str(target)


def restore(src, target):
    crm.require(not target.exists(), "恢复目标须为新目录")
    files = json.loads((src / "checksums.json").read_text())
    for name, digest in files.items():
        f = src / name
        crm.require(
            src.resolve() in f.resolve().parents and crm.sha(f.read_bytes()) == digest,
            "校验失败",
        )
    with closing(sqlite3.connect(src / "career.sqlite")) as db:
        crm.require(
            db.execute("pragma integrity_check").fetchone()[0] == "ok", "数据库损坏"
        )
    crm.require(
        set(files)
        == {
            str(f.relative_to(src))
            for f in src.rglob("*")
            if f.is_file() and f != src / "checksums.json"
        },
        "备份存在未登记文件",
    )
    crm.require(
        not any(f.is_symlink() for f in src.rglob("*")), "请使用无符号链接的本地备份"
    )
    shutil.copytree(src, target)


def upload(x, folder):
    ext = Path(x["name"]).suffix.lower()
    crm.require(
        ext in ".jpg .jpeg .png .webp .heic .pdf .doc .docx .txt .rtf .md".split(),
        "不支持该格式",
    )
    path = DATA / folder / (uuid.uuid4().hex + ext)
    path.write_bytes(base64.b64decode(x["file"], validate=True))
    return path


def dispatch(db, x):
    op = x["op"]
    if op == "openings":
        import discovery

        return discovery.openings(db, x["company"], x.get("platform") is True)
    if op == "capture":
        import discovery

        return discovery.capture(db, x["company"], x["url"])
    if op == "greeting":
        a = crm.application(db, x["id"])
        crm.require(a["material"]["action"] == "打招呼", "仅支持站内招呼")
        return crm.greeting_plan(a["payload"], a["analysis"], a["profile"])
    if op == "setup":
        first_run.setup(x)
        return True
    if op in ("preview", "inspect"):
        a = crm.application(db, x["id"])
        observation = None
        if op == "inspect":
            crm.require(
                a["updated"] == x["updated"] and not a["payload"].get("blocked"),
                "岗位受限或记录已变化",
            )
            try:
                observation = ego.inspect(
                    a["payload"], resume=x.get("resume_login") is True
                )
            except ego.LoginRequired as e:
                return dict(
                    manual=True,
                    message=str(e),
                    updated=a["updated"],
                    channel=a["payload"]["channel"],
                )
            crm.require(
                crm.application(db, a["id"])["updated"] == a["updated"],
                "岗位已更新，请重新打开",
            )
        return rehearsal.preview(db, x["id"], observation)
    if op == "doctor":
        return ego.doctor()
    if op == "backup":
        return backup(db)
    db.execute("begin immediate")
    if op == "inbox":
        t = x.get("text", "").strip()
        f = upload(x, "inbox") if x.get("file") else None
        if f:
            try:
                t += "\n" + crm.ingest(f)
            except Exception:
                t += "\n文件已保存，需人工核读"
        crm.require(t.strip(), "请输入正文或上传资料")
        t = re.sub(
            r"(?i)([?&])(?:access_token|xsec_token|session|cookie|token)=[^&\s]+", "", t
        )
        fields = extract(t, crm.config())
        idx = db.execute(
            "insert into inbox(at,content,filename,parsed) values(?,?,?,?)",
            (crm.now(), t, f.name if f else "", crm.dump(fields)),
        ).lastrowid
        return idx
    if op == "add":
        aid = crm.add(db, x["job"])
        db.execute("update inbox set aid=? where id=?", (aid, x.get("inbox")))
        return aid
    if op == "map":
        return map_fields(x["fields"], crm.read("candidate"), x.get("resume", ""))
    if op == "batch":
        return [
            crm.decision(db, dict(r, op="approve", confirmed=x.get("confirmed")))
            for r in x["items"]
        ]
    if op in [
        "resolve",
        "edit",
        "hold",
        "reject",
        "restore",
        "approve",
        "claim",
        "receipt",
        "resume",
    ]:
        return crm.decision(db, x)
    if op == "register":
        crm.require(
            x["name"].lower().endswith(".pdf") and Path(x["name"]).name == x["name"],
            "需要 PDF",
        )
        dest = DATA / "resumes" / x["name"]
        crm.require(not dest.exists(), "请使用新版本文件名")
        f = upload(x, "resumes")
        try:
            content = crm.ingest(f)
            crm.require(
                content.strip() and f.read_bytes().startswith(b"%PDF-"), "不可读 PDF"
            )
            f.rename(dest)
        finally:
            f.unlink(missing_ok=True)
        entries = crm.read("resumes")
        entries.append(
            dict(
                file=dest.name,
                version=x["version"],
                lang=x["lang"],
                market=x["market"],
                active=True,
                content=content[:12000],
                tags=x["tags"].split(),
                sha=crm.sha(dest.read_bytes()),
                created=crm.now(),
                updated=crm.now(),
                experiences=[],
            )
        )
        crm.write("resumes", entries)
        crm.refresh_matches(db)
    elif op == "save":
        name, v = x["name"], x["value"]
        crm.require(
            name in ("settings", "candidate", "companies", "resumes"), "无此配置"
        )
        if name == "settings":
            crm.require(v["active"] in v["profiles"], "当前配置不存在")
            for c in v["profiles"].values():
                crm.require(
                    len(c["weights"]) == 6
                    and min(c["weights"]) >= 0
                    and sum(c["weights"]) == 100,
                    "六项权重总和须为 100",
                )
                for k in ("market", "lang", "keywords", "cities", "types"):
                    crm.require(k in c, "缺少 " + k)
        if name == "candidate":
            crm.require(
                set(crm.read(name)) <= set(v) and len(v["projects"]) >= 1,
                "档案字段不完整",
            )
            crm.require(
                all(
                    isinstance(p.get("tags"), list) and p.get("summary")
                    for p in v["projects"]
                ),
                "项目需包含标签和摘要",
            )
        if name == "companies":
            crm.require(
                isinstance(v, list)
                and all(isinstance(c, dict) and c.get("name") for c in v),
                "公司需要名称",
            )
        if name == "resumes":
            old = {r["file"]: r for r in crm.read(name)}
            for r in v:
                crm.require(
                    all(k in r for k in ("file", "lang", "market", "active", "tags")),
                    "简历索引不完整",
                )
                for k in ("sha", "content", "created"):
                    r[k] = old[r["file"]][k]
        crm.write(name, v)
        if name != "companies":
            crm.refresh_matches(db)
        crm.event(db, None, "更新配置", name)
    elif op == "note":
        aid = x.get("id")
        kind, t = x["kind"], x["text"].strip()
        crm.require(
            t
            and kind
            in [
                "偏好",
                "面试邀约",
                "面试中",
                "Offer",
                "拒绝",
                "招聘方回复",
                "补充材料",
                "面试反馈",
                "回复草稿",
                "已读",
                "岗位关闭",
                "放弃",
            ],
            "缺少记录",
        )
        if aid:
            a = crm.application(db, aid)
            if kind in ("面试邀约", "面试中"):
                db.execute(
                    "insert into interviews(aid,at,detail) values(?,?,?)",
                    (aid, x["date"], t),
                )
            if kind not in ("偏好", "面试反馈", "回复草稿"):
                crm.require(
                    a["status"] not in ("待核验", "已批准"), "请先处理当前审批或核验"
                )
                crm.event(db, aid, kind, "手工登记 " + t)
        db.execute(
            "insert into feedback(aid,at,kind,content) values(?,?,?,?)",
            (aid, crm.now(), kind, t),
        )
    elif op == "delete":
        table = x["table"]
        crm.require(table in ("feedback", "inbox"), "不支持")
        if table == "inbox":
            f = db.execute(
                "select filename from inbox where id=?", (x["id"],)
            ).fetchone()
            if f and f[0]:
                (DATA / "inbox" / Path(f[0]).name).unlink(missing_ok=True)
        db.execute("delete from " + table + " where id=?", (x["id"],))
    else:
        raise ValueError("未知操作")
    return True


def export(db):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["记录", "时间", "公司", "岗位或主题", "渠道", "状态", "附件", "凭证"])

    def safe(row):
        w.writerow(
            [
                "'" + str(v) if str(v).lstrip().startswith(("=", "+", "-", "@")) else v
                for v in row
            ]
        )

    s = crm.state(db)
    for a in s["apps"]:
        safe(
            [
                a["id"],
                a["updated"],
                a["company"],
                a["title"],
                a["payload"]["channel"],
                a["status"],
                a["material"]["attachment"],
                crm.dump([e for e in s["evidence"] if e["aid"] == a["id"]]),
            ]
        )
    for m in s["mail"]:
        safe(
            [
                m["id"],
                m["at"],
                "",
                m["subject"],
                "Gmail",
                m["status"],
                m["files"],
                m["id"],
            ]
        )
    return out.getvalue().encode("utf-8-sig")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, body, mime="application/json", status=200):
        if not isinstance(body, bytes):
            body = crm.dump(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != HOST:
            return self.send_error(403)
        path = unquote(self.path.partition("?")[0])
        if path in ("/state", "/export.csv"):
            with closing(crm.connect()) as db:
                if path == "/state":
                    return self.respond(crm.state(db))
                return self.respond(export(db), "text/csv")
        if path.startswith("/resume/"):
            name = path[8:]
            try:
                crm.check_file(name)
                return self.respond(
                    (DATA / "resumes" / name).read_bytes(), "application/pdf"
                )
            except (ValueError, OSError):
                return self.send_error(404)
        asset = {
            "/": ("web/index.html", "text/html"),
            "/app.js": ("web/app.js", "text/javascript"),
            "/style.css": ("web/style.css", "text/css"),
            "/ats.mjs": ("vendor/ats-vendor.mjs", "text/javascript"),
        }.get(path)
        if asset:
            return self.respond((ROOT / asset[0]).read_bytes(), asset[1])
        self.send_error(404)

    def do_POST(self):
        if (
            self.path != "/action"
            or self.headers.get("Host") != HOST
            or self.headers.get("Origin") != "http://" + HOST
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.send_error(403)
        try:
            n = int(self.headers["Content-Length"])
            crm.require(0 < n < 24000000, "文件过大")
            x = json.loads(self.rfile.read(n))
            with closing(crm.connect()) as db, db:
                result = dispatch(db, x)
            self.respond(result)
        except Exception as e:
            self.respond(
                {
                    "error": str(e)
                    if isinstance(e, ValueError)
                    else "操作未完成，请核对字段、凭证和文件"
                },
                status=400,
            )


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:2] == ["restore"]:
        restore(Path(sys.argv[2]), Path(sys.argv[3]))
        sys.exit()
    first_run.initialize()
    with closing(crm.connect()) as db, db:
        crm.init(db)
        if sys.argv[1:2] == ["sync"]:
            crm.check_mailbox(sys.argv[4] if len(sys.argv) > 4 else "")
            crm.sync(db, *(json.loads(Path(f).read_text()) for f in sys.argv[2:4]))
            db.commit()
            sys.exit()
    print("http://" + HOST, flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()

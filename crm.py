import hashlib
import json
import os
import re
import sqlite3
import subprocess
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

from adapters import CHANNELS, EMAIL
from analysis import draft, evaluate

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("CAREER_DATA", ROOT / "data")).resolve()


def now():
    return datetime.now(timezone.utc).isoformat()


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(name):
    return json.loads((DATA / (name + ".json")).read_text())


def write(name, obj):
    tmp = DATA / (name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2))
    tmp.replace(DATA / (name + ".json"))


def config():
    s = read("settings")
    return s["profiles"][s["active"]]


def rows(db, sql, *params):
    return [dict(r) for r in db.execute(sql, params)]


def connect():
    db = sqlite3.connect(DATA / "career.sqlite", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("pragma foreign_keys=on")
    return db


def init(db):
    v = db.execute("pragma user_version").fetchone()[0]
    require(v <= 2, "数据库版本过新")
    if not v:
        db.executescript((ROOT / "schema.sql").read_text())
    if v < 2:
        if v == 1:
            target = DATA / (
                "pre-v2-" + datetime.now().strftime("%Y%m%d%H%M%S%f") + ".sqlite"
            )
            from contextlib import closing

            with closing(sqlite3.connect(target)) as backup:
                db.backup(backup)
                require(
                    backup.execute("pragma integrity_check").fetchone()[0] == "ok",
                    "迁移备份校验失败",
                )
        db.executescript("""
          BEGIN IMMEDIATE;
          ALTER TABLE mail ADD COLUMN role TEXT NOT NULL DEFAULT '';
          CREATE TABLE mail_checks(account TEXT PRIMARY KEY, checked TEXT, since TEXT, scanned INTEGER);
          PRAGMA user_version=2;
          COMMIT;
        """)


def event(db, aid, status, detail):
    db.execute(
        "insert into events(at,aid,status,detail) values(?,?,?,?)",
        (now(), aid, status, detail),
    )
    if aid:
        db.execute(
            "update applications set status=?,updated=? where id=?",
            (status, now(), aid),
        )


def check_file(name):
    if not name:
        return ""
    f = DATA / "resumes" / name
    require(f.name == name and f.is_file() and not f.is_symlink(), "附件缺失")
    item = next((r for r in read("resumes") if r["file"] == name), None)
    raw = f.read_bytes()
    require(
        item and sha(raw) == item["sha"] and raw.startswith(b"%PDF-"),
        "简历已改变，需重新注册",
    )
    return item["sha"]


def application(db, aid):
    row = db.execute(
        "select a.*,j.company,j.title,j.city,s.payload from applications a join jobs j on j.id=a.job join sources s on s.id=a.source where a.id=?",
        (aid,),
    ).fetchone()
    require(row, "记录不存在")
    d = dict(row)
    for k in ("payload", "material", "analysis"):
        d[k] = json.loads(d[k])
    return d


def snapshot(a):
    return sha(
        dump(
            [
                a["id"],
                a["payload"],
                a["material"],
                check_file(a["material"]["attachment"]),
                read("settings"),
                read("candidate"),
            ]
        ).encode()
    )


def history(db, email):
    return (
        rows(db, "select * from mail where instr(lower(recipient),lower(?))>0", email)
        if email
        else []
    )


def greeting_plan(job, analysis, profile=None):
    from greetings import compose

    settings = read("settings")
    cfg = settings["profiles"][profile or settings["active"]]
    resumes = [
        r
        for r in read("resumes")
        if r["market"] == cfg["market"] and r["lang"] == cfg["lang"]
    ]
    examples = (
        read("greeting_examples") if (DATA / "greeting_examples.json").exists() else []
    )
    return compose(job, read("candidate"), analysis, resumes, examples)


def add(db, j):
    require(read("candidate").get("name"), "请先填写个人档案")
    for k in ("company", "title", "jd", "channel"):
        require(j.get(k, "").strip(), "缺少 " + k)
    require(j["channel"] in CHANNELS, "渠道未注册")
    for k in ("url", "city", "email", "team", "external_id", "contact"):
        j[k] = j.get(k, "").strip()
    require(not j["url"] or re.match(r"https?://[^\s]+$", j["url"]), "链接格式不正确")
    require(not j["email"] or re.fullmatch(EMAIL, j["email"]), "邮箱格式不正确")
    cfg = config()
    if j["url"]:
        from urllib.parse import urlsplit

        link = urlsplit(j["url"])
        require(
            link.hostname and not link.username and not link.password,
            "链接不可包含账号信息",
        )
        require(
            not re.search(
                r"(?i)[?&](access_token|xsec_token|session|cookie|token)=",
                "?" + link.query,
            ),
            "请去掉链接中的访问凭据",
        )
    if j["channel"] == "邮件":
        require(j["email"], "请填写收件邮箱")
    if re.search("已下线|已招满|停止招聘|职位关闭|不再接受申请", j["jd"]):
        j["closed"] = True
    if j.get("subject_rule") and not j.get("email"):
        j.setdefault("risks", []).append("存在标题规则，请核对收件方式")

    def norm(s):
        return re.sub(r"[\W_]", "", s.casefold())

    def alias(s):
        return next(
            (
                norm(k)
                for k, v in cfg.get("aliases", {}).items()
                if norm(s) in map(norm, v)
            ),
            norm(s),
        )

    key = sha(
        dump(
            [
                j[k]
                for k in (
                    "channel",
                    "company",
                    "title",
                    "url",
                    "email",
                    "contact",
                    "jd",
                    "city",
                    "team",
                    "external_id",
                )
            ]
        ).encode()
    )
    old = db.execute("select id from applications where source=?", (key,)).fetchone()
    if old:
        return old[0]
    possible = set()
    job = None
    for row in rows(db, "select * from sources"):
        other = json.loads(row["payload"])
        same = alias(j["company"]) == alias(other["company"]) and alias(
            j["company"]
        ) not in ("未知", "待确认")
        equal = all(norm(j[k]) == norm(other[k]) for k in ("title", "city", "team"))
        identical = (
            j["jd"] == other["jd"]
            and len(j["jd"]) >= 50
            and j["city"]
            and not (
                j["external_id"]
                and other["external_id"]
                and j["external_id"] != other["external_id"]
            )
        )
        if (
            same
            and equal
            and (
                identical
                or j["external_id"]
                and j["external_id"] == other["external_id"]
                and j["channel"] == other["channel"]
            )
        ):
            job = row["job"]
        elif (
            (
                same
                and (
                    norm(j["title"]) == norm(other["title"])
                    or SequenceMatcher(None, j["jd"][:2000], other["jd"][:2000]).ratio()
                    > 0.72
                )
            )
            or (j["email"] and j["email"] == other["email"])
            or (j["url"] and j["url"] == other["url"])
        ):
            possible.add(row["job"])
    if not job:
        job = db.execute(
            "insert into jobs(company,title,city) values(?,?,?)",
            (j["company"], j["title"], j["city"]),
        ).lastrowid
    db.execute("insert into sources values(?,?,?)", (key, job, dump(j)))
    p = read("candidate")
    result = evaluate(j, p, cfg, read("resumes"))
    possible.discard(job)
    if possible:
        result["possible_duplicates"] = sorted(possible)
        result["risks"].append("疑似重复岗位 " + str(sorted(possible)))
    prior = history(db, j["email"])
    if prior:
        result["risks"].append(f"该地址有 {len(prior)} 封历史邮件，须检查是否同岗")
    if j["email"]:
        result["risks"].append(
            "个人邮箱"
            if re.search("@(gmail|qq|163|outlook)\\.", j["email"], re.I)
            else "域名邮箱，招聘身份需核实"
        )
    if j["channel"] == "BOSS直聘":
        result["greeting"] = greeting_plan(j, result)
    mat = draft(j, p, cfg, result)
    aid = db.execute(
        "insert into applications(job,source,material,analysis,profile,updated,status) values(?,?,?,?,?,?,?)",
        (
            job,
            key,
            dump(mat),
            dump(result),
            read("settings")["active"],
            now(),
            "已发现",
        ),
    ).lastrowid
    event(db, aid, "已发现", j["channel"])
    event(db, aid, "岗位关闭" if j.get("closed") else "待审批", "规则分析及文案初稿")
    return aid


def refresh_matches(db):
    settings = read("settings")
    person, resumes = read("candidate"), read("resumes")
    for row in rows(
        db,
        "select id from applications where status in ('待审批','暂缓','已拒绝','操作失败')",
    ):
        a = application(db, row["id"])
        cfg = settings["profiles"].get(a["profile"])
        if not cfg or not cfg.get("intent"):
            continue
        result = evaluate(a["payload"], person, cfg, resumes)
        old = a["analysis"]
        if a["material"]["action"] == "打招呼":
            result["greeting"] = greeting_plan(a["payload"], result, a["profile"])
        if old.get("possible_duplicates"):
            result["possible_duplicates"] = old["possible_duplicates"]
        for risk in old["risks"]:
            if (
                risk.startswith(("疑似重复岗位", "该地址有", "个人邮箱", "域名邮箱"))
                and risk not in result["risks"]
            ):
                result["risks"].append(risk)
        if result != old:
            db.execute(
                "update applications set analysis=?,updated=? where id=?",
                (dump(result), now(), a["id"]),
            )


def decision(db, x):
    a = application(db, x["id"])
    aid = a["id"]
    op = x["op"]
    require(a["updated"] == x["updated"], "记录已变化，请刷新")
    if op == "restore":
        require(a["status"] in ("暂缓", "已拒绝"), "仅能恢复暂缓或移除的岗位")
        event(db, aid, "待审批", "恢复到岗位池，需本人重新审批")
        return aid
    if op == "resolve":
        require(a["status"] in ("待审批", "暂缓"), "仅可调整尚未批准的来源")
        target = x["target"]
        possible = a["analysis"].pop("possible_duplicates", [])
        require(possible and (target == 0 or target in possible), "无效的关联选择")
        a["analysis"]["risks"] = [
            v for v in a["analysis"]["risks"] if not v.startswith("疑似重复岗位 ")
        ]
        if target:
            require(
                rows(db, "select id from jobs where id=?", target), "岗位记录已变化"
            )
            db.execute("update sources set job=? where id=?", (target, a["source"]))
            db.execute("update applications set job=? where id=?", (target, aid))
            db.execute(
                "delete from jobs where id=? and not exists(select 1 from sources where job=?)",
                (a["job"], a["job"]),
            )
        db.execute(
            "update applications set analysis=? where id=?", (dump(a["analysis"]), aid)
        )
        event(
            db,
            aid,
            "待审批",
            "人工关联岗位 #" + str(target) if target else "人工确认独立岗位",
        )
        return aid
    if op in ("approve", "claim") and a["payload"].get("deadline"):
        from zoneinfo import ZoneInfo

        require(
            datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
            <= a["payload"]["deadline"],
            "岗位已过截止日期，请重新核查",
        )
    if op in ("edit", "hold", "reject", "approve"):
        require(
            a["status"] in ["待审批", "暂缓", "已批准", "操作失败"], "当前状态不可编辑"
        )
        m = a["material"]
        if op == "edit":
            for k in ("subject", "body", "attachment", "form"):
                if k in x:
                    m[k] = x[k]
            check_file(m["attachment"])
            require(
                isinstance(m["form"], list)
                and all(
                    isinstance(f, dict) and isinstance(f.get("label"), str)
                    for f in m["form"]
                ),
                "表单格式错误",
            )
            db.execute(
                "insert into feedback(aid,at,kind,content) values(?,?,?,?)",
                (aid, now(), "修改前文案", dump(application(db, aid)["material"])),
            )
            db.execute("update applications set material=? where id=?", (dump(m), aid))
        if op == "approve":
            j = a["payload"]
            require(
                not a["analysis"].get("possible_duplicates"), "请先处理疑似重复岗位"
            )
            require(a["profile"] in read("settings")["profiles"], "原求职配置缺失")
            require(
                not j.get("blocked") and not j.get("closed") and not j.get("verify"),
                "入口或岗位未核实，需补录新来源",
            )
            require(
                x.get("confirmed") is True and m["body"].strip(),
                "须本人确认完整内容、风险和来源",
            )
            require(
                j["email"] if m["action"] == "邮件投递" else j["url"], "缺少目标地址"
            )
            if m["action"] in ("打招呼", "询问投递方式"):
                require(not m["attachment"], "此动作不可发送附件")
            if m["attachment"]:
                registered = next(
                    (r for r in read("resumes") if r["file"] == m["attachment"]), None
                )
                cfg = read("settings")["profiles"][a["profile"]]
                require(
                    registered
                    and registered["market"] == cfg["market"]
                    and registered["lang"] == cfg["lang"],
                    "附件市场或语言与岗位配置不符",
                )
            if m["action"] == "邮件投递":
                require(m["subject"].strip() and "\n" not in m["subject"], "核对主题")
            if m["action"] not in ("打招呼", "询问投递方式"):
                require(m["attachment"], "缺少简历")
            from analysis import map_fields

            mapped = map_fields(m["form"], read("candidate"), m["attachment"])
            require(
                not any(q["source"] == "本人独立完成" for q in mapped),
                "测评须在平台本人完成",
            )
            require(
                not any(
                    q["source"] == "本人逐次确认" and original.get("value")
                    for q, original in zip(mapped, m["form"])
                ),
                "敏感项请留空，在站点本人处理",
            )
            require(
                not any(
                    q["key"] == "resume" and original.get("value") != m["attachment"]
                    for q, original in zip(mapped, m["form"])
                ),
                "表单附件与所选文件不一致",
            )
            require(
                not rows(
                    db,
                    "select id from applications where job=? and id!=? and status not in ('待审批','暂缓','已拒绝','岗位关闭','操作失败')",
                    a["job"],
                    aid,
                ),
                "同岗已有审批或外部记录",
            )
        status = dict(edit="待审批", approve="已批准", hold="暂缓", reject="已拒绝")[op]
        db.execute(
            "insert into approvals values(?,?,?,?,?)",
            (aid, now(), op, snapshot(a) if op == "approve" else "", dump(m)),
        )
        event(db, aid, status, "本地操作，未外发")
    elif op == "claim":
        require(a["status"] == "已批准", "未批准或已领取")
        r = db.execute(
            "select digest,at from approvals where aid=? order by rowid desc", (aid,)
        ).fetchone()
        require(
            r["digest"] == snapshot(a)
            and (
                datetime.now(timezone.utc) - datetime.fromisoformat(r["at"])
            ).total_seconds()
            < 86400,
            "材料、配置已变或授权已过期，重新审批",
        )
        require(x.get("preflight", "").strip(), "先检查站内历史或 Gmail 已发送")
        event(db, aid, "待核验", x["preflight"])
        return a
    elif op == "receipt":
        require(a["status"] == "待核验", "先领取任务，禁止重复登记")
        proof = x["proof"].strip()
        require(len(proof) > 5 and x.get("verified") is True, "需要真实凭证和人工核验")
        status = {
            "打招呼": "已打招呼·待发送简历",
            "邮件投递": "已邮件投递",
            "网申提交": "网申已提交",
            "站内投递": "已站内投递",
            "询问投递方式": "已私信询问",
            "发送简历": "已发送简历",
        }.get(a["material"]["action"], "已提交")
        if x.get("failed"):
            status = "操作失败"
        elif status == "已邮件投递":
            require(
                re.fullmatch("[0-9a-fA-F]{12,32}", proof)
                and not rows(db, "select id from mail where id=?", proof),
                "需要新的 Gmail 消息 ID",
            )
        db.execute("insert into evidence values(?,?,?,?)", (aid, now(), proof, status))
        event(db, aid, status, "人工核验 " + proof)
    elif op == "resume":
        require(a["status"] == "已打招呼·待发送简历", "需先核实招呼送达")
        m = dict(
            a["material"],
            action="发送简历",
            body="您好，附上我的简历，感谢您的时间！",
            attachment=a["analysis"]["resume"],
        )
        db.execute("update applications set material=? where id=?", (dump(m), aid))
        event(db, aid, "待审批", "单独申请发送简历")
    return aid


def check_mailbox(email):
    account = read("settings").get("gmail_account")
    if account:
        from email.utils import parseaddr

        require(
            parseaddr(email or "")[1].casefold() == account.casefold(),
            "Gmail 账号不匹配，请先核对连接",
        )


def sync(db, items, replies):
    for m in items:
        if not m["to"]:
            continue
        status = (
            "待分类"
            if re.search("^(fwd|re):|待附简历|询问", m["subject"], re.I)
            else "已发求职邮件"
        )
        db.execute(
            """insert into mail(id,thread,at,recipient,subject,files,status,role) values(?,?,?,?,?,?,?,?)
            on conflict(id) do update set role=excluded.role
            where excluded.role != '' and mail.role=''""",
            (
                m["id"],
                m["thread_id"],
                m["date"],
                ", ".join(m["to"]),
                m["subject"],
                dump(m["files"]),
                status,
                m.get("role", "")[:120],
            ),
        )
    for r in replies:
        if not rows(db, "select id from mail where thread=?", r["thread_id"]):
            continue
        t = r["snippet"]
        kind = (
            "收件回执"
            if re.search("已收到|已收悉|自动回复", t)
            else "面试邀约待确认"
            if re.search("面试|interview", t, re.I)
            else "来信待确认"
        )
        db.execute(
            "insert or ignore into messages values(?,?,?,?,?,?)",
            (r["id"], r["thread_id"], r["date"], r["from_"], t, kind),
        )


def ingest(filename):
    if filename.suffix.lower() in (".doc", ".docx", ".rtf"):
        cmd = ["/usr/bin/textutil", "-convert", "txt", "-stdout", str(filename)]
    elif filename.suffix.lower() in (".txt", ".md"):
        return filename.read_text()
    else:
        cmd = [
            str(DATA / "reader" if (DATA / "reader").exists() else ROOT / "reader"),
            str(filename),
        ]
    return subprocess.check_output(cmd, timeout=60, stderr=subprocess.DEVNULL).decode()[
        :60000
    ]


def state(db):
    s = {
        k: rows(
            db,
            "select * from "
            + k
            + (
                " order by rowid desc"
                if k == "jobs"
                else " order by julianday(at) desc, rowid desc"
            ),
        )
        for k in (
            "jobs",
            "events",
            "evidence",
            "messages",
            "inbox",
            "feedback",
            "interviews",
            "approvals",
        )
    }
    s["mail"] = rows(db, "select * from mail order by julianday(at) desc, id desc")
    s["apps"] = [
        application(db, r[0])
        for r in db.execute(
            "select id from applications order by julianday(updated) desc, id desc"
        )
    ]
    recipients = {}
    for message in s["mail"]:
        for address in re.findall(EMAIL, message["recipient"]):
            recipients.setdefault(address.casefold(), []).append(message["id"])
    for a in s["apps"]:
        j = a["payload"]
        addresses = {
            m.casefold() for m in re.findall(EMAIL, j["jd"] + " " + j.get("email", ""))
        }
        a["prior_mail"] = {
            email: recipients[email]
            for email in sorted(addresses)
            if email in recipients
        }
    s["mail_check"] = db.execute(
        "select checked,since,scanned from mail_checks where account=?",
        (read("settings").get("gmail_account", ""),),
    ).fetchone()
    if s["mail_check"]:
        s["mail_check"] = dict(s["mail_check"])
    s.update({k: read(k) for k in ["candidate", "settings", "companies", "resumes"]})
    from matching import company_for

    for a in s["apps"]:
        a["target"] = company_for(a["company"], s["companies"])
    from discovery import scannable

    s["scannable"] = [c["name"] for c in s["companies"] if scannable(c)]
    s["directory"] = [c["name"] for c in s["companies"]]
    s["channels"] = CHANNELS
    return s

"""Dry runs and evidence checks. No transport, approval or claim in this module."""

import re
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from urllib.parse import urlsplit

import crm
from analysis import map_fields


def mail_preview(a):
    m = a["material"]
    dest = a["payload"]["email"]
    crm.require(
        re.fullmatch(crm.EMAIL, dest) and m["subject"].strip(), "缺少邮件地址或主题"
    )
    pdf = m["attachment"]
    digest = crm.check_file(pdf)
    crm.require(digest, "邮件必须携带简历")
    msg = EmailMessage(policy=policy.SMTP)
    msg["To"] = dest
    msg["Subject"] = m["subject"]
    msg.set_content(m["body"])
    msg.add_attachment(
        (crm.DATA / "resumes" / pdf).read_bytes(),
        maintype="application",
        subtype="pdf",
        filename=pdf,
    )
    parsed = BytesParser(policy=policy.default).parsebytes(msg.as_bytes())
    parts = list(parsed.iter_attachments())
    crm.require(
        len(parts) == 1
        and parts[0].get_filename() == pdf
        and crm.sha(parts[0].get_payload(decode=True)) == digest,
        "邮件附件往返校验失败",
    )
    crm.require(
        str(parsed["To"]) == dest
        and str(parsed["Subject"]) == m["subject"]
        and parsed.get_body().get_content().splitlines() == m["body"].splitlines(),
        "邮件内容往返校验失败",
    )
    return digest


def inspect_page(a, obs):
    text = obs["text"]
    norm = lambda s: re.sub(r"\s", "", s).casefold()
    if a["payload"]["channel"] == "小红书":
        if not text:
            return "未读到笔记正文"
        if re.search("已招满|停止招聘|招聘结束|暂停招聘", text):
            return "岗位关闭"
        if norm(a["title"]) not in norm(text + obs.get("title", "")):
            return "岗位需看图核对"
        email = a["payload"].get("email", "")
        addresses = {s.lower() for s in re.findall(crm.EMAIL, text)}
        if not email or addresses != {email.lower()}:
            return "邮箱需看图核对"
        return "笔记正文含岗位和目标邮箱"
    crm.require(
        norm(a["title"]) in norm(text + " " + obs.get("title", "")), "未匹配当前职位"
    )
    if re.search(
        "无法投递|已下线|已招满|职位关闭|不再接受申请|no longer accepting", text, re.I
    ):
        return "岗位关闭"
    if re.search("已投递|继续沟通|已申请|already applied", text, re.I):
        return "疑似已有记录"
    controls = {
        "打招呼": "立即沟通",
        "站内投递": "投个简历|投递简历",
        "网申提交": "提交申请|(?:^|\n)投递(?:\n|$)|(?:^|\n)Apply(?:\n|$)|立即投递|申请职位|投递简历|立即申请|Submit application|Apply for this job",
        "邮件投递": "Apply by email|邮件投递",
    }
    match = re.search(controls.get(a["material"]["action"], r"(?!)"), text, re.I)
    return match[0] if match else "未定位入口"


def preview(db, aid, obs=None):
    a = crm.application(db, aid)
    j, m = a["payload"], a["material"]
    checks = []
    todo = []
    if not m["body"].strip():
        todo.append("缺少正文")
    if j.get("blocked") or j.get("closed"):
        todo.append("来源受限或已关闭")
    if a["analysis"].get("possible_duplicates"):
        todo.append("先确认疑似重复岗位")
    if crm.rows(
        db,
        "select aid from evidence join applications on aid=applications.id where job=? and evidence.status!='操作失败'",
        a["job"],
    ):
        todo.append("该岗位已有回执，核对动作范围")
    if m["action"] == "邮件投递":
        digest = mail_preview(a)
        checks.append("本地邮件往返校验通过，收件人、主题、正文和 PDF 一致")
        count = len(crm.history(db, j["email"]))
        checks.append(f"本地已发索引命中 {count} 封")
        if count:
            todo.append("同地址有历史邮件，先核实是否重复")
        todo.append("发送前复查 Gmail 已发送和招聘邮箱来源")
    else:
        digest = crm.check_file(m["attachment"])
        if m["action"] in ("打招呼", "询问投递方式"):
            crm.require(not digest, "沟通动作不能附带文件")
            checks.append(f"仅文案 {len(m['body'])} 字，未附简历")
        else:
            crm.require(digest, "未选择简历")
        if not j["url"]:
            todo.append("缺少投递入口")
        todo.append("核对本人登录账号、招聘人和站内历史")
        if m["action"] == "站内投递":
            todo.append("确认平台实际可选简历与审批版本一致")
    if digest:
        checks.append("PDF 完整 · SHA-256 " + digest[:12])
    if obs:
        entry = inspect_page(a, obs)
        checks.append("ego 页面检查 · " + entry)
        if j["channel"] == "小红书":
            todo.append("逐图核对岗位、招聘邮箱与置顶评论，未核实前暂停执行")
        if entry in ("岗位关闭", "疑似已有记录", "未定位入口"):
            todo.append("暂停执行，重新核对职位状态")
    elif j["url"]:
        checks.append("来源域名 " + str(urlsplit(j["url"]).hostname) + "（本地记录）")
    form = map_fields(
        obs.get("fields", []) if obs and m["action"] == "网申提交" else m["form"],
        crm.read("candidate"),
        m["attachment"],
    )
    if form:
        checks.append(
            f"表单 {len(form)} 项，{sum(not q['value'] for q in form)} 项待填写或本人确认"
        )
    return dict(
        id=aid,
        mode="仅演练",
        action=m["action"],
        checks=checks,
        todo=todo,
        form=form,
        updated=a["updated"],
    )


def verify_site(db, aid, receipt):
    a = crm.application(db, aid)
    j, m = a["payload"], a["material"]
    crm.require(
        a["status"] == "待核验" and m["action"] != "邮件投递", "非待核验站内动作"
    )
    for key, value in [
        ("url", j["url"]),
        ("company", j["company"]),
        ("title", j["title"]),
        ("action", m["action"]),
        ("contact", j["contact"]),
    ]:
        crm.require(receipt.get(key) == value, "回执与任务不符 " + key)
    saved = db.execute(
        "select digest from approvals where aid=? order by rowid desc", (aid,)
    ).fetchone()
    crm.require(saved and saved["digest"] == crm.snapshot(a), "批准内容已变")
    expected = {
        "打招呼": "消息已送达",
        "站内投递": "已投递",
        "网申提交": "申请已提交",
        "发送简历": "简历已发送",
        "询问投递方式": "消息已送达",
    }
    crm.require(
        receipt.get("result") == expected.get(m["action"]) and receipt.get("result"),
        "缺少对应的成功凭证",
    )
    crm.require(receipt.get("attachment", "") == m["attachment"], "附件不符")
    crm.require(receipt.get("account_checked") is True, "账号未核验")
    stamp = crm.datetime.fromisoformat(receipt["at"].replace("Z", "+00:00"))
    crm.require(
        stamp.tzinfo
        and crm.datetime.fromisoformat(a["updated"])
        <= stamp
        <= crm.datetime.now(crm.timezone.utc),
        "时间不符",
    )
    crm.decision(
        db,
        dict(
            op="receipt",
            id=aid,
            updated=a["updated"],
            verified=True,
            proof=receipt["proof"],
        ),
    )
    return receipt["result"]

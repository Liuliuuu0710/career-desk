"""Channels describe handoffs. No service credentials or network side effects."""

import re
from urllib.parse import urlsplit

CHANNELS = {}
EMAIL = r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[A-Za-z]{2,}"


def register(name, domains, action, evidence, provider="授权浏览器"):
    CHANNELS[name] = dict(
        domains=domains,
        action=action,
        evidence=evidence,
        provider=provider,
        mode="人工辅助",
        login="执行前核对本人账号",
        limits="逐项确认，验证或限流时停止",
        capabilities=["extract_job", "prepare_application", "协助核验"],
    )


register("BOSS直聘", ["zhipin.com"], "打招呼", "当前会话、岗位、招聘人、送达状态")
register("实习僧", ["shixiseng.com"], "站内投递", "成功提示或已投记录")
register(
    "小红书",
    ["xiaohongshu.com", "rednote.com", "xhslink.com"],
    "询问投递方式",
    "私信会话或 Gmail 消息 ID",
    "ego lite / 小红书 MCP / Gmail",
)
register("企业官网", [], "网申提交", "申请编号或成功页")
register("邮件", [], "邮件投递", "Gmail 已发送消息 ID", "Gmail MCP")


def extract(text, cfg):
    def field(pattern):
        m = re.search(pattern, text, re.I | re.M)
        return m[1].strip() if m else ""

    url = field(r'(https?://[^\s，。；）<>"]+)')
    host = urlsplit(url).hostname or ""
    email = field("(" + EMAIL + ")")
    channel = next(
        (
            k
            for k, v in CHANNELS.items()
            if any(host == d or host.endswith("." + d) for d in v["domains"])
            or k in text
        ),
        "企业官网" if url else "邮件" if email else "企业官网",
    )
    title = field(
        r"^(?:岗位名称|职位名称|岗位|职位|title)[:： ]+([^\n]{2,65})"
    ) or field(
        r"^(?:\d{1,2}[.、 ]+)?([^\n]{1,36}(?:实习生|产品经理|product engineer|\bintern\b)[^\n]{0,14})$"
    )
    if not title:
        title = field(r"^((?!.*(?:we are hiring|招聘海报))[^\n]{2,32}实习)$")
    company = field(r"^(?:公司名称|公司|企业|company)[:： ]+([^\n]{1,60})")
    city = field(r"^(?:城市|地点|工作地点|city)[:： ]+([^\n]{1,40})") or next(
        (c for c in cfg["cities"] if c in text), ""
    )
    intent = next(
        (
            v
            for k, v in [
                ("发过", "查重"),
                ("投过", "查重"),
                ("回复", "查看回复"),
                ("新增", "搜索岗位"),
                ("找一下", "搜索岗位"),
                ("网申", "网申"),
                ("哪版", "选简历"),
                ("招呼", "打招呼"),
            ]
            if k in text and len(text) < 180
        ),
        "分析岗位",
    )
    return dict(
        url=url,
        channel=channel,
        email=email,
        title=title,
        company=company,
        city=city,
        intent=intent,
        subject_rule=field(
            r"(?:邮件主题|邮件标题|邮件命名|subject)(?:请注明|格式)?[：:]\s*([^\n]+)"
        ),
    )

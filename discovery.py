"""Parse visible employer pages. An index hit alone is never an opening."""

import json
import re
from urllib.parse import urlsplit, quote
from datetime import date, datetime
from zoneinfo import ZoneInfo
from matching import company_for
import crm
from analysis import evaluate

# Layouts describe public detail paths, never an employer directory.
ROUTES = {
    "ats": (r"/[\w-]+/position/\d+/detail", ""),
    "campus": (r"/campus/(?:intern/)?position/\d+", ""),
    "cards": (r"/", ""),
    "positions": (r"/campus/positions/\d+", r"(?:type=0)?"),
    "post": (r"/post_detail\.html", r"postid=\d+"),
    "union": (r"/web/position/detail", r"highlightType=campus&jobUnionId=\d+"),
}


def layout(c):
    try:
        u = urlsplit(c.get("url") or "")
    except ValueError:
        return ""
    if (
        u.scheme != "https"
        or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", u.netloc)
        or (
            u.fragment
            and not re.fullmatch(r"/jobs[?]to=internship&type=internship", u.fragment)
        )
        or re.search(r"token|secret|session|auth|cookie|password", u.query, re.I)
    ):
        return ""
    if u.fragment:
        return "cards" if u.path == "/" and not u.query else ""
    if u.netloc.endswith(".jobs.feishu.cn") and not u.path.strip("/"):
        return ""
    if u.netloc.endswith(".jobs.feishu.cn"):
        return "ats"
    return c.get("layout", "") if c.get("layout") in ROUTES else ""


def scannable(c):
    return layout(c) in ("ats", "campus", "union", "post", "cards")


CLOSED = r"无法投递|已下线|已招满|职位关闭|结束招聘|停止招聘|职位已过期|不再接受申请|当前职位已下线|职位已结束|job not found|no longer accepting|position is closed"


def employer(url, directory=None):
    u = urlsplit(url)
    if u.scheme != "https":
        return ""
    try:
        if directory is None:
            directory = crm.read("companies")
    except FileNotFoundError:
        return ""
    names = []
    for c in directory:
        kind = layout(c)
        if not kind:
            continue
        index = urlsplit(c["url"])
        if index.netloc != u.netloc:
            continue
        if (
            kind == "ats"
            and index.path.strip("/").split("/")[0] != u.path.strip("/").split("/")[0]
        ):
            continue
        if kind == "cards":
            if not index.fragment or not re.fullmatch(r"/details[?]id=\d+", u.fragment):
                continue
        elif u.fragment:
            continue
        path, query = ROUTES[kind]
        if re.fullmatch(path, u.path) and re.fullmatch(query, u.query):
            names.append(c["name"])
    return names[0] if len(names) == 1 else ""


def intern_url(url):
    return bool(
        re.fullmatch(r"https://www\.shixiseng\.com/intern/inn_[a-zA-Z0-9_-]+", url)
    )


def remote_scope(text):
    """Require both a remote arrangement and evidence of cross-border work."""
    if re.search(
        r"不(?:接受|可|提供|支持|允许|考虑)?(?:异地)?远程|仅限现场|需现场办公|no remote|on[- ]site only",
        text,
        re.I,
    ):
        return ""
    if not re.search(
        r"海外(?:市场|社媒|社交|运营|用户|产品|增长|社区|内容|项目|业务|团队|达人|品牌)|出海|国际市场|全球(?:化|用户|市场)|international (?:users|markets)|global (?:users|markets)",
        text,
        re.I,
    ):
        return ""
    if re.search(
        r"远程实习|全程远程|支持远程|远程办公|远程协作|全程线上办公|[（(]远程[）)]|(?:^|\n)remote\b|remote internship",
        text,
        re.I,
    ):
        if re.search(
            r"美国境内|US[- ]only|United States only|remote.{0,12}(?:USA|United States|\bUS\b)",
            text,
            re.I,
        ):
            return "远程 · 限美国境内"
        return "远程 · 所在地待确认"
    return ""


def parse_intern(url, text, company, directory):
    """Only use the posting and its own company card, never related listings."""
    crm.require(intern_url(url), "需要无跟踪参数的实习僧职位链接")
    post, sep, card = text.partition("公司简介")
    crm.require(
        sep
        and not re.search(
            CLOSED + "|已投递|已申请|请先登录|(?:^|\n)安全验证(?:$|[，。！\n])",
            post,
            re.I,
        ),
        "岗位已关闭、已投递或信息不完整",
    )
    owner = next((x.strip() for x in card.splitlines() if x.strip()), "")
    crm.require(company_for(owner, directory) == company, "招聘主体与目标公司不符")
    lines = [line.strip() for line in post.splitlines() if line.strip()]
    i = next(
        i for i, line in enumerate(lines) if re.match(r"^\d{4}-\d\d-\d\d.*刷新", line)
    )
    crm.require(i > 0 and "投个简历" in lines, "未看到在招入口")
    title = lines[i - 1]
    details = lines[i + 1]
    city = re.search(r"(?:/天|／天|面议|/月)\s*([^\s]+)", details)
    jd = post.partition("职位描述：")[2].split("投递要求")[0].strip()
    crm.require(len(jd) >= 65 and "实习" in post, "无法确认岗位正文")
    deadline = re.search(r"截止日期[：:]\s*(\d{4}-\d\d-\d\d)", post)
    crm.require(
        deadline
        and date.fromisoformat(deadline[1])
        >= datetime.now(ZoneInfo("Asia/Shanghai")).date(),
        "截止日期缺失或已过期",
    )
    return dict(
        remote_scope=remote_scope(post),
        company=company,
        title=title,
        city=city[1] if city else "",
        channel="实习僧",
        url=url,
        jd=details + "\n" + jd,
        deadline=deadline[1],
        winter=bool(re.search("寒假实习|冬季实习", post)),
        opening="实习僧可见投递入口",
    )


def parse(url, text):
    company = employer(url)
    crm.require(company, "不支持的招聘详情地址")
    crm.require(
        not re.search(
            CLOSED + "|已投递|已申请|请先登录|(?:^|\n)安全验证(?:$|[，。！\n])",
            text,
            re.I,
        ),
        "岗位关闭、已申请或需本人核对",
    )
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    crm.require(
        any(l in ("投递简历", "立即申请", "投递", "Apply") for l in lines),
        "未看到申请入口",
    )
    team = ""
    role_type = ""
    if urlsplit(url).fragment:
        title = lines[lines.index("分享") - 1]
        city = lines[lines.index("工作地点") + 1]
        crm.require("在校生" in text or "实习" in text, "未确认实习要求")
        body = (
            "实习生计划 · "
            + text.partition("工作内容")[2].partition("投递简历")[0].strip()
        )
    elif any(line.startswith("职位类型：") for line in lines):
        pos = next(i for i, line in enumerate(lines) if line.startswith("职位类型："))
        title = lines[pos - 1]
        role_type = lines[pos].partition("：")[2].strip()
        city = next(
            re.sub(r"市(?=，|、|$)", "", line.split("：", 1)[1])
            for line in lines
            if line.startswith("工作地点：")
        )
        body = text.partition("工作职责")[2].split("社区精选")[0]
        crm.require("实习" in title or "/intern/" in url, "未确认实习性质")
    elif "/post_detail.html" in url:
        pos = lines.index("日常实习")
        title = lines[pos - 2]
        city = ""
        body = "日常实习\n" + text.split("岗位描述\n")[-1].split("参加面试的城市")[0]
    elif "分享职位" in lines and "基础信息" in lines:
        pos = lines.index("分享职位")
        title, city = lines[pos - 3], lines[pos - 1].replace(" / ", "、")
        team = lines[lines.index("在招业务") + 1] if "在招业务" in lines else ""
        body = text.split("基础信息\n")[-1].split("在招业务")[0]
    elif "/web/position/detail" in url:
        title = lines[lines.index("实习-日常实习") - 1]
        city = next(
            x[5:].removesuffix("市") for x in lines if x.startswith("工作地点：")
        )
        team = next((x[3:] for x in lines if x.startswith("部门：")), "")
        body = text.split("岗位职责\n")[-1].split("一起成长")[0]
    elif (
        "登录" in lines
        and "职位描述" in lines
        and "实习" in lines[lines.index("登录") + 2]
    ):
        pos = lines.index("登录") + 1
        title = lines[pos]
        city, marker, _ = lines[pos + 1].partition("实习")
        crm.require(
            marker and len(city) <= 12 and "职位描述" in lines, "请核对实习地点与职责"
        )
        body = text.split("职位描述", 1)[1].split("\n投递")[0]
    elif "Responsibilities" in lines:
        pos = lines.index("Responsibilities")
        title = lines[pos - 2]
        city = {
            "Hangzhou": "杭州",
            "Beijing": "北京",
            "Shenzhen": "深圳",
            "Shanghai": "上海",
        }.get(lines[pos - 1].split("Intern")[0].strip(), "")
        body = text.split("Responsibilities")[-1].split("\nApply")[0]
    else:
        pos = lines.index("登录") + 1
        title = lines[pos]
        meta = lines[pos + 1]
        crm.require(
            "全职" not in meta
            and "正式" not in meta
            and ("实习" in meta or "实习" in title or lines[pos + 2] == "实习"),
            "不是实习岗位",
        )
        city = meta.partition("实习")[0]
        crm.require("职位描述" in lines, "未读到职位描述")
        body = text.split("职位描述\n", 1)[-1].split("\n投递")[0]
    crm.require(
        ("实习" in text or "Internship" in text or body.startswith("实习生计划"))
        and len(body.strip()) >= 65
        and title
        and title in text,
        "岗位正文或实习条件不完整",
    )
    return dict(
        company=company,
        title=title,
        city=city,
        team=team,
        role_type=role_type,
        url=url,
        channel="企业官网",
        jd=body.strip(),
        winter=bool(
            re.search("寒假实习|冬季实习|winter internship", title + " " + body, re.I)
        ),
        remote_scope=remote_scope(title + "\n" + body),
        opening="官网详情可申请",
    )


def discover(db, jobs):
    seen = {
        json.loads(r[0]).get("url") for r in db.execute("select payload from sources")
    }
    seen = {
        url.split("?")[0]
        if url and url.startswith("https://www.shixiseng.com/intern/")
        else url
        for url in seen
    }
    added = []
    cfg = crm.config()
    person = crm.read("candidate")
    resumes = crm.read("resumes")

    def signature(j):
        return tuple(
            re.sub(r"\s+", "", j.get(k, "")).lower()
            for k in ("company", "title", "city", "jd")
        )

    exact = {
        signature(json.loads(r[0])) for r in db.execute("select payload from sources")
    }
    for j in jobs:
        if signature(j) in exact:
            continue
        if not j.get("url") or j["url"] in seen or re.search(CLOSED, j["jd"], re.I):
            continue
        if (
            j["city"]
            and not j.get("remote_scope")
            and cfg.get("cities")
            and not any(c in j["city"] for c in cfg["cities"])
        ):
            continue
        preference = re.search(
            r"(?:20)?(2\d)\s*届(?:毕业生|在校生|学生)?\s*优先", j["jd"]
        )
        if preference and preference[1] != person.get("graduation", "")[2:4]:
            j.setdefault("verify", "核实招聘方届别偏好是否影响申请")
        language = re.search(
            r"(日语|韩语|德语|法语|西班牙语)(?:达到|为|要求)?母语", j["jd"]
        )
        if language and language[1] not in json.dumps(
            [person, resumes], ensure_ascii=False
        ):
            continue
        if re.search("无薪|无报酬|无实习补贴", j["jd"]):
            j.setdefault("verify", "需本人确认薪资和补贴条件")
        result = evaluate(j, person, cfg, resumes)
        if re.search(
            r"计算机(?:相关专业|科学.{0,30}相关专业)(?!优先|背景优先)", j["jd"]
        ) and not re.search(
            "计算机|人工智能|软件工程|数据科学", person.get("major", "")
        ):
            j.setdefault("verify", "核实专业限制，当前档案未明确满足")
        if result["match"].get("reason") or result["checks"]["毕业届别"].startswith(
            "届别不符"
        ):
            continue
        j["checked_at"] = crm.now()
        added.append(crm.add(db, j))
        seen.add(j["url"])
        exact.add(signature(j))
    return added


def capture(db, company, url):
    """Direct read from a public job URL, without taking any approval action."""
    import ego

    internship = intern_url(url)
    crm.require(
        company and (internship or employer(url) == company),
        "请提供官方职位或实习僧详情链接",
    )
    obs = ego.inspect({"channel": "实习僧" if internship else "企业官网", "url": url})
    text = obs.get("text", "")
    existing = next(
        (
            a
            for a in crm.rows(
                db,
                "select a.id,a.status,s.payload from applications a join sources s on a.source=s.id",
            )
            if (
                json.loads(a["payload"]).get("url", "").split("?")[0]
                if internship
                else json.loads(a["payload"]).get("url")
            )
            == url
        ),
        None,
    )
    if existing and internship:
        owner = json.loads(existing["payload"])["company"]
        crm.require(
            company_for(owner, crm.read("companies")) == company,
            "已有记录归属不同，需先核对",
        )
    if (
        existing
        and existing["status"] == "待审批"
        and re.search(r"(?m)^\s*(已投递|已申请)\s*$", text.partition("公司简介")[0])
    ):
        crm.event(db, existing["id"], "暂缓", "来源显示已投递，需本人复核，未登记回执")
        return "已暂缓，来源提示已投递"
    if (
        existing
        and re.search(
            CLOSED, text.partition("公司简介")[0] if internship else text, re.I
        )
        and (
            json.loads(existing["payload"])["title"] in text + obs.get("title", "")
            or "该职位已下线" in text
        )
    ):
        if existing["status"] in ("待审批", "暂缓", "操作失败", "已批准"):
            crm.event(db, existing["id"], "岗位关闭", "来源已显示停止投递")
        return "来源显示该岗位已关闭"
    try:
        j = (
            parse_intern(url, text, company, crm.read("companies"))
            if internship
            else parse(url, text)
        )
    except (IndexError, ValueError, StopIteration) as e:
        if internship:
            return "跳过 · " + (
                str(e) if isinstance(e, ValueError) else "无法核对详情格式"
            )
        raise ValueError(
            "未找到完整的在招岗位，可能已下线、已投递或页面未加载完成"
        ) from e
    if existing:
        old = json.loads(existing["payload"])
        if old["title"] != j["title"] or old["jd"] != j["jd"]:
            return "原岗位内容有变化，请对照官网核实。已保留原稿"
        if existing["status"] == "待审批":
            old["checked_at"] = crm.now()
            db.execute(
                "update sources set payload=? where id=(select source from applications where id=?)",
                (crm.dump(old), existing["id"]),
            )
        return "已核对该岗位，未重复添加"
    ids = discover(db, [j])
    return (
        "已收录，打开详情查看简历匹配依据"
        if ids
        else "岗位不符合当前意向、城市或届别，未收录"
    )


def openings(db, company, platform=False):
    """Only use a locally configured recruitment listing."""
    import ego
    from pathlib import Path

    catalog = crm.read("companies")
    entry = next((c for c in catalog if c["name"] == company), None)
    crm.require(entry, "请先添加目标公司")
    if platform:
        url = (
            "https://www.shixiseng.com/interns?keyword="
            + quote(company)
            + "&page=1&type=intern"
        )
    else:
        crm.require(scannable(entry), "暂不支持该公司")
        url = entry["url"]

    def belongs(link):
        return intern_url(link) if platform else employer(link, catalog) == company

    known = {}
    for row in db.execute(
        "select payload,status from sources join applications on source=sources.id"
    ):
        link = json.loads(row[0]).get("url", "")
        if platform:
            link = link.split("?")[0]
        if belongs(link) and (not platform or json.loads(row[0])["company"] == company):
            known[link] = row[1]
    previous = [link for link, status in known.items() if status == "待审批"]
    script = (
        Path(__file__).with_name("listings.js").read_text()
        + """
const name='Career Desk 招聘目录'
const existing=(await listTaskSpaces()).find(t=>t.name===name)
if(existing && existing.ownership!=='agent') throw Error('manual')
const task=existing?await useTaskSpace(name):await createTaskSpace(name)
const p=task.page('p1')
const url=INDEX_URL
const cards=new URL(url).hash.startsWith("#/jobs?")
try {
  try {await p.goto(url,{timeout:16000})} catch(e) {if(!/timeout|timed out/i.test(e.message)) throw e}
  try {await p.waitForFunction(()=>document.querySelector('div[class^="item___"]') || /安全验证|请先登录/.test(document.body?.innerText||'') || [...document.links].some(a=>/\\/(?:intern\\/inn_|position\\/\\d+|post_detail|position\\/detail)/.test(a.pathname)&&a.getClientRects().length),undefined,{timeout:26000})}
  catch(e){if(!/timeout|timed out/i.test(e.message)) throw e}
  const result=cards?await collectCampusCards(p,task,new URL(url).origin,80):await collectListings(p,new URL(url).origin,80)
  console.log('CAREER_INDEX:'+JSON.stringify(result))
  if(result.manual)await task.handOff()
  else await task.finish({keep:[]})
} catch(e) {throw e}
""".replace("INDEX_URL", json.dumps(url))
    )
    with ego._busy:
        raw = ego.run(script, timeout=360)
    line = next(
        (x[13:] for x in raw.splitlines() if x.startswith("CAREER_INDEX:")), None
    )
    crm.require(line, "未收到职位列表")
    result = json.loads(line)
    crm.require(not result.get("manual"), "页面跳转或需要本人验证，已停止")
    ranked = sorted(
        result["rows"],
        key=lambda row: (
            not re.search(r"寒假|冬季|远程|winter|remote", row[2], re.I),
            not re.search(r"实习|intern", row[2], re.I),
            not re.search(r"AI|出海|具身|创作|智能|大模型|海外|Agent", row[1], re.I),
        ),
    )
    urls = [row[0] for row in ranked if belongs(row[0])]
    fresh = list(dict.fromkeys(u for u in urls if u not in known))
    return {
        "urls": fresh + previous,
        "fresh": len(fresh),
        "listed": len(set(urls)),
        "pages": result["pages"],
        "stop": result["stop"],
        "total": result["total"],
    }

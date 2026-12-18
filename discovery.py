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
 "ats": (r"/[\w-]+/position/\d+/detail",""),
 "campus": (r"/campus/(?:intern/)?position/\d+",""),
 "positions": (r"/campus/positions/\d+",r"(?:type=0)?"),
 "post": (r"/post_detail\.html",r"postid=\d+"),
 "union": (r"/web/position/detail",r"highlightType=campus&jobUnionId=\d+"),
}

def layout(c):
    u=urlsplit(c.get("url",""))
    if u.scheme!="https" or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}",u.netloc) or u.fragment or re.search(r"token|secret|session|auth|cookie|password",u.query,re.I):
        return ""
    if u.netloc.endswith(".jobs.feishu.cn"):
        return "ats"
    return c.get("layout","") if c.get("layout") in ROUTES else ""

def scannable(c):
    return layout(c) in ("ats","campus","union","post")

CLOSED = r"无法投递|已下线|已招满|职位关闭|结束招聘|停止招聘|职位已过期|不再接受申请|当前职位已下线|职位已结束|job not found|no longer accepting|position is closed"


def employer(url):
    u = urlsplit(url)
    if u.scheme != "https" or u.fragment:
        return ""
    try:
        directory = crm.read("companies")
    except FileNotFoundError:
        return ""
    names=[]
    for c in directory:
        index=urlsplit(c.get("url",""))
        if index.netloc != u.netloc or not layout(c):
            continue
        kind=layout(c)
        if kind=="ats" and index.path.split("/")[1]!=u.path.split("/")[1]:
            continue
        path,query=ROUTES[kind]
        if re.fullmatch(path,u.path) and re.fullmatch(query,u.query):
            names.append(c["name"])
    return names[0] if len(names)==1 else ""


def intern_url(url):
    return bool(
        re.fullmatch(r"https://www\.shixiseng\.com/intern/inn_[a-zA-Z0-9_-]+", url)
    )


def parse_intern(url, text, company, directory):
    """Only use the posting and its own company card, never related listings."""
    crm.require(intern_url(url), "需要无跟踪参数的实习僧职位链接")
    post, sep, card = text.partition("公司简介")
    crm.require(
        sep and not re.search(CLOSED + "|已投递|已申请|请先登录|安全验证", post, re.I),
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
    scope = ""
    if (
        re.search("远程实习|全程远程|支持远程", post)
        and re.search("海外|出海|国际市场|全球用户", post)
        and not re.search("不(?:接受|可|提供|支持|允许)?远程|仅限现场", post)
    ):
        scope = "远程 · 所在地待确认"
    return dict(
        remote_scope=scope,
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
        not re.search(CLOSED + "|已投递|已申请|请先登录|安全验证", text, re.I),
        "岗位关闭、已申请或需本人核对",
    )
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    crm.require(
        any(l in ("投递简历", "立即申请", "投递", "Apply") for l in lines),
        "未看到申请入口",
    )
    team = ""
    if any(line.startswith("职位类型：") for line in lines):
        pos=next(i for i,line in enumerate(lines) if line.startswith("职位类型："))
        title=lines[pos-1]
        city=next(line.split("：",1)[1].removesuffix("市") for line in lines if line.startswith("工作地点："))
        body=text.split("工作职责",1)[-1].split("社区精选")[0]
        crm.require("实习" in title or "/intern/" in url,"未确认实习性质")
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
    elif "登录" in lines and "职位描述" in lines and "实习" in lines[lines.index("登录")+2]:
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
        meta=lines[pos+1]
        crm.require("全职" not in meta and "正式" not in meta and ("实习" in meta or "实习" in title or lines[pos+2]=="实习"),"不是实习岗位")
        city = meta.partition("实习")[0]
        body = text.split("职位描述\n")[-1].split("\n投递")[0]
    crm.require(
        ("实习" in text or "Internship" in text)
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
        url=url,
        channel="企业官网",
        jd=body.strip(),
        winter=bool(re.search("寒假实习|冬季实习|winter internship",title+" "+body,re.I)),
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
    for j in jobs:
        if not j.get("url") or j["url"] in seen or re.search(CLOSED, j["jd"], re.I):
            continue
        if (
            j["city"]
            and not j.get("remote_scope")
            and cfg.get("cities")
            and not any(c in j["city"] for c in cfg["cities"])
        ):
            continue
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
        return intern_url(link) if platform else employer(link) == company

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
    script = Path(__file__).with_name("listings.js").read_text()+"""
const name='Career Desk 招聘目录'
const existing=(await listTaskSpaces()).find(t=>t.name===name)
if(existing && existing.ownership!=='agent') throw Error('manual')
const task=existing?await useTaskSpace(name):await createTaskSpace(name)
const p=task.page('p1')
const url=INDEX_URL
try {
  try {await p.goto(url,{timeout:16000})} catch(e) {if(!/timeout|timed out/i.test(e.message)) throw e}
  try {await p.waitForFunction(()=>/安全验证|请先登录/.test(document.body?.innerText||'') || [...document.links].some(a=>/\\/(?:intern\\/inn_|position\\/\\d+|post_detail|position\\/detail)/.test(a.pathname)&&a.getClientRects().length),undefined,{timeout:26000})}
  catch(e){if(!/timeout|timed out/i.test(e.message)) throw e}
  const result=await collectListings(p,new URL(url).origin,80)
  console.log('CAREER_INDEX:'+JSON.stringify(result))
  if(result.manual)await task.handOff()
  else await task.finish({keep:[]})
} catch(e) {throw e}
""".replace("INDEX_URL",json.dumps(url))
    with ego._busy:
        raw=ego.run(script, timeout=360)
    line=next((x[13:] for x in raw.splitlines() if x.startswith("CAREER_INDEX:")),None)
    crm.require(line,"未收到职位列表")
    result=json.loads(line)
    crm.require(not result.get("manual"),"页面跳转或需要本人验证，已停止")
    urls=[row[0] for row in result["rows"] if belongs(row[0])]
    fresh = list(
        dict.fromkeys(u for u in urls if u not in known)
    )
    return {
        "urls": fresh + previous,
        "fresh": len(fresh),
        "listed": len(set(urls)),
        "pages": result["pages"],
        "stop": result["stop"],
        "total":result["total"],
    }

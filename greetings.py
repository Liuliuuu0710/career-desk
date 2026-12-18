"""Match responsibilities to resume-backed examples for first contact."""

import re


def compact(text):
    return re.sub(r"\s+", "", text).casefold()


def sections(job):
    text = job.get("duties") or job["jd"]
    parts = re.split(
        r"任职要求|任职资格|岗位要求|加分项|优先条件|我们希望你", text, maxsplit=1
    )
    duties = re.split(r"岗位职责|工作职责|职责描述|你将负责", parts[0], maxsplit=1)[-1]
    return (
        compact(job["title"]),
        compact(duties),
        compact(parts[1] if len(parts) > 1 else ""),
    )


def relevance(terms, fields):
    hits = []
    for term in dict.fromkeys(terms):
        key = compact(term)
        if not key or key in {
            "ai",
            "产品",
            "实习",
            "实习生",
            "产品经理",
            "运营",
            "设计",
            "工作",
        }:
            continue
        for field, weight in zip(fields, (7, 5, 1 if fields[1] else 4)):
            if key in field:
                generic = key in {
                    "ai产品",
                    "ai应用",
                    "ai工具",
                    "agent",
                    "平台",
                    "原型",
                    "demo",
                    "产品调研",
                    "用户反馈",
                    "竞品调研",
                    "市场调研",
                    "aicoding",
                    "客户需求",
                }
                hits.append((1 if generic else weight * min(7, len(key)), term))
                break
    hits.sort(reverse=True)
    return sum(x[0] for x in hits[:3]), [x[1] for x in hits[:3]]


def choose(job, person, resumes, examples, preferred):
    fields = sections(job)
    sources = {
        r["file"]: compact(r["content"])
        for r in resumes
        if r.get("active") and r.get("content")
    }
    choices = []
    for ex in examples:
        score, hits = relevance(ex["needs"], fields)
        if not hits or not ex["proof"]:
            continue
        for name, content in sources.items():
            if all(compact(term) in content for term in ex["proof"]):
                choices.append(
                    (score, name == preferred, dict(ex, hits=hits, source=name))
                )
    if choices:
        return max(choices, key=lambda row: row[:2])[2]
    # A new profile may not yet have reviewed examples. Use only its own summaries.
    for project in person.get("projects", []):
        score, hits = relevance(project.get("tags", []), fields)
        if hits and project.get("summary"):
            choices.append(
                (
                    score,
                    False,
                    dict(
                        body=project["summary"],
                        hits=hits,
                        proof=[project.get("name") or hits[0]],
                        source="个人档案",
                    ),
                )
            )
    return (
        max(choices, key=lambda row: row[0])[2]
        if choices
        else dict(body=person.get("intro", ""), hits=[], proof=[], source="个人档案")
    )


def compose(job, person, analysis, resumes=(), examples=()):
    ex = choose(job, person, resumes, examples, analysis.get("resume"))
    year = person.get("graduation", "")[:4]
    degree = person.get("degree", "")
    identity = " ".join(
        x
        for x in [person.get("school"), year[-2:] + " 届" + degree if year else degree]
        if x
    )
    opening = (
        f"您好，我是{person['name']}" + ("，" + identity if identity else "") + "。"
    )
    story = ex["body"].strip()
    if story and not story.endswith(("。", "！", "？")):
        story += "。"
    if not story:
        story = f"想了解{job['title']}的工作内容。"
    days, months = person.get("days"), person.get("months")
    timing = f"每周可到岗 {days} 天，能实习 {months} 个月。" if days and months else ""
    short = opening + story + timing
    return dict(
        body=opening
        + story
        + ex.get("detail", "")
        + timing
        + ex.get("ask", "方便发您简历吗？"),
        short=short,
        source=ex["source"],
        proof=ex["proof"],
        hits=ex["hits"],
    )


def greeting(job, person, analysis):
    return compose(job, person, analysis)["body"]

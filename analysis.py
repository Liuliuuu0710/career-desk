import re

from adapters import CHANNELS
from matching import match_role
from greetings import greeting
from vendor.keywords import keyword_in_text as has


def evaluate(job, person, cfg, resumes):
    title, body = job["title"], job["jd"]
    text = title + "。" + body

    def hits(tags, s=text):
        return [k for k in tags if has(k, s)]

    def rank(item):
        return len(hits(item["tags"])) + 2 * len(hits(item["tags"], title))

    projects = sorted(person["projects"], key=rank, reverse=True)
    tags = list(dict.fromkeys(k for p in projects for k in hits(p["tags"])))

    def fit(r):
        return 2 * rank(r) + sum(has(k, r.get("content", "")) for k in tags)

    options = [
        r
        for r in resumes
        if r["active"] and r["market"] == cfg["market"] and r["lang"] == cfg["lang"]
    ]
    chosen = max(options, key=fit, default={})
    risks = list(job.get("risks", []))
    checks = {}
    for key, pattern, available in [
        (
            "每周天数",
            r"(?:每周(?:至少|实习|到岗|出勤|工作|\s)*([1-7])\s*天|([1-7])\s*天[／/]周)",
            person["days"],
        ),
        (
            "周期（月）",
            r"(?:(?:实习|至少|不少于|持续|建议)\s*)?([1-9]\d?)(?:[-~–至]\d+)?\s*个月",
            person["months"],
        ),
    ]:
        m = re.search(pattern, text)
        checks[key] = (
            "待确认"
            if not m
            else "已满足"
            if int(next(x for x in m.groups() if x)) <= available
            else "超出已确认条件"
        )
    cohort = re.sub(r"(?:暂无|不招|不收|不接受)\s*(?:20)?2\d\s*届", "", text)
    preference = re.compile(r"(?:20)?2\d\s*届(?:毕业生|在校生|学生)?\s*优先")
    if preference.search(cohort):
        risks.append("招聘方写明届别偏好，需核实是否接受其他届别")
        cohort = preference.sub("", cohort)
    years = re.findall(
        r"(?:20)?(2\d)(?=\s*(?:届|(?:或|、|/|至|-)\s*(?:20)?2\d\s*届))", cohort
    )
    if (
        years
        and re.search(r"届及以后", cohort)
        and int(person["graduation"][2:4]) >= int(years[-1])
    ):
        years.append(person["graduation"][2:4])
    checks["毕业届别"] = (
        "待确认"
        if not years
        else "已满足"
        if person["graduation"][2:4] in years
        else "届别不符，核对范围"
    )
    window = re.search(
        r"毕业起止时间要求\s*(\d{4}-\d\d)-\d\d\s*-\s*(\d{4}-\d\d)-\d\d", body
    )
    if window and re.fullmatch(r"\d{4}-\d\d", person["graduation"]):
        month = person["graduation"]
        checks["毕业届别"] = (
            "已满足"
            if window[1] < month < window[2]
            else "待确认"
            if month in window.groups()
            else "届别不符，核对范围"
        )
    checks["类型"] = (
        "已满足" if hits(cfg["types"], title) or "日常实习" in body else "待确认"
    )
    checks["学历"] = (
        "已满足"
        if person["degree"] in body or "研究生" in body and person["degree"] == "硕士"
        else "待确认"
    )
    checks["语言"] = (
        "已满足"
        if "英语" in body
        and any("英语可作为工作语言" in f for f in person.get("facts", []))
        else "待确认"
    )
    checks["专业"] = "核对专业范围" if "专业" in text else "待确认"
    checks["工作授权"] = "本人确认"
    checks["地点"] = job["city"] or "待确认"
    checks["工作方式"] = next(
        iter(hits(["远程", "线下", "on-site", "hybrid", "remote"])), "待确认"
    )
    if cfg.get("work_mode") and not hits([cfg["work_mode"]]):
        risks.append("工作方式需确认")
    if cfg.get("salary"):
        risks.append(
            "核对薪资下限 " + str(cfg["salary"]) + cfg["currency"] + "/" + cfg["period"]
        )
    low = hits(["人工标注", "数据标注", "会议纪要", "行政提效", "买量", "进度跟踪"])
    growth = hits(
        [
            "设计",
            "研发",
            "上线",
            "0到1",
            "迭代",
            "需求",
            "交付",
            "评测",
            "实验",
            "定义",
            "原型",
            "优化",
            "复盘",
            "design",
            "ship",
            "build",
            "research",
        ]
    )
    if low:
        risks.append("确认实际工作占比 • " + "、".join(low))
    gaps = [
        k
        for k in hits(
            [
                "SFT",
                "RLHF",
                "后训练",
                "营收建模",
                "revenue modeling",
                "Golang",
                "Java",
                "C++",
                "深度学习",
                "博士",
                "BYOK",
            ]
        )
        if not has(k, str(person["skills"]))
    ]
    cities = cfg["cities"]
    condition = 1 - 0.09 * cities.index(job["city"]) if job["city"] in cities else 0.5
    bad = any(v.startswith(("超出", "届别不符")) for v in checks.values())
    if bad:
        risks.append("硬条件存在冲突，须先核实")
    match = {}
    if cfg.get("intent"):
        match = match_role(job, cfg, options)
        chosen = {"file": match["resume"]}
        proof = match["evidence"]
        target = match["track"] != "AI 产品与运营" or match["priority"]
        components = [
            0 if match["reason"] else 1 if target else 0.65,
            sum(1 if e["jd"].lower() == e["resume"].lower() else 0.65 for e in proof)
            / max(4, len(proof) + len(match["missing"])),
            min(1, len(match["keywords"]) / 4),
            1 if match["priority"] else 0.4,
            0 if bad else condition,
            min(1, len(growth) / 3),
        ]
        tags = [e["skill"] for e in proof]
        growth = []
        if match["reason"]:
            risks.append(match["reason"])
        if not proof:
            risks.append("简历正文缺少对应职责证据")
        match["review"] = match["reason"] or (
            "时间或届别需复核" if bad else "简历证据不足" if len(proof) < 2 else ""
        )
    else:
        primary = hits(
            cfg.get("primary", [])
            + cfg["keywords"]
            + [
                "Agent",
                "AI产品经理",
                "AIGC",
                "AI产品实习",
                "多模态",
                "生成式",
                "AI应用",
            ]
        )
        direction = (
            1
            if primary
            else 0.73
            if hits(cfg.get("secondary", []) + ["AI", "产品", "智能"])
            else 0.32
        )
        components = [
            direction * (0.55 if low and len(growth) < 2 else 1),
            min(1, 0.2 + len(tags) * 0.13),
            min(1, 0.2 + len(growth) * 0.2),
            0.8
            if hits(["导师", "带教", "创始人", "商业化", "open-source", "mentor"])
            else 0.5,
            0 if bad else max(0.1, condition),
            1 if hits(["海外", "国际", "global", "international", "英文"]) else 0.4,
        ]
    parts = [round(w * x, 1) for w, x in zip(cfg["weights"], components)]
    score = round(sum(parts))
    if match and not match["review"] and score < 60:
        match["review"] = "意向与简历综合匹配偏低"
    if match.get("review"):
        score = min(score, 49)
    if job.get("blocked") or job.get("closed"):
        score = min(score, 39)
    return dict(
        match=match,
        score=score,
        grade="S"
        if score >= 85
        else "A"
        if score >= 70
        else "B"
        if score >= 60
        else "C",
        parts=parts,
        checks=checks,
        reasons=tags + growth[:3],
        gaps=gaps,
        risks=risks,
        resume=chosen.get("file", ""),
        question="实习生能独立负责哪段工作？团队怎样衡量"
        + ("、".join(growth[:2]) or "产品")
        + "的效果？",
        stories=[p["summary"] for p in projects[:2]],
    )


def draft(j, p, c, m):
    action = (
        "邮件投递"
        if j.get("email") and j["channel"] in ("企业官网", "小红书", "邮件")
        else CHANNELS[j["channel"]]["action"]
    )
    role = j["title"]
    subject = (
        j.get("subject_rule", "").replace("应聘岗位", role).replace("姓名", p["name"])
        or f"应聘 {j['company']} · {role}｜{p['name']}｜{p['school']}"
    )
    intro = f"您好！我是{p['name']}，{p['school']} {p['graduation'][:4]} 届{p['degree']}，{p['intro']}，{p['start']}，每周 {p['days']} 天，可连续实习 {p['months']} 个月以上。"
    focus = "、".join(m["reasons"][:3]) or role
    thought = "我想先从用户放弃任务的那一步入手，结合访谈和操作记录，验证改动能否提高任务完成率。"
    for k, v in [
        (
            "计费|billing",
            "我会把一次设计任务拆成预估费用、执行中提醒和完成后账单，观察用户能否解释每次扣费，再同时看任务成功率与续费率。",
        ),
        (
            "可视化|图解",
            "我想把原图、模型输出和人工修订放在同一视图，让使用者能追溯判断依据，并记录哪些错误最耗费复核时间。",
        ),
        (
            "视频|创作",
            "我会让创作者带着同一份分镜测试，记录从第一次生成到可交付成片的修改次数和耗时。",
        ),
        (
            "协作|Agent",
            "我关心多步任务中断后，用户能否看懂已完成的步骤、恢复进度，并在关键操作前保留决定权。",
        ),
    ]:
        if re.search(k, j["jd"], re.I):
            thought = v
            break
    story = "".join(m["stories"][:1] if m.get("match") else m["stories"])
    if re.search("用户反馈|社群|留存", j["jd"]) and not re.search(
        "计费|billing", j["jd"]
    ):
        thought = "我会先回访注册后没有完成首次任务的用户，把卡点做成一个短教程和一处产品改动，分别验证哪种方式更能促成第二次使用。"
    body = (
        intro
        + "\n\n我想应聘"
        + role
        + "，尤其关注"
        + focus
        + "。"
        + story
        + "\n\n"
        + thought
        + "期待和您交流！"
    )
    if action == "打招呼":
        body = m.get("greeting", {}).get("body") or greeting(j, p, m)
    elif action == "询问投递方式":
        body = (
            "您好！看到您发布的"
            + role
            + "，想了解岗位是否仍在招聘，以及方便通过什么渠道投递简历？谢谢！"
        )
    elif c["lang"] == "en":
        subject = role + " | " + p["name"]
        body = f"Hello,\n\nI am applying for {role} at {j['company']}. I study at {p['school']} and expect to graduate in {p['graduation']}. {p.get('intro_en', '')} I would like to discuss how your team evaluates {focus}.\n\nBest,\n{p['name']}"
    if action == "邮件投递" and c["lang"] == "zh" and p.get("assets"):
        if (
            re.search("视频生成|AIGC|创作者|图像生成", text := j["jd"] + role, re.I)
            and len(p["assets"]) > 1
        ):
            body += "\n\n团队作品 " + p["assets"][1]
        elif re.search("agent|工程|FDE", text, re.I):
            body += "\n\nGitHub " + p["assets"][0]
    return dict(
        action=action,
        subject=subject if action == "邮件投递" else "",
        body=body,
        form=[],
        attachment=m["resume"] if action not in ("打招呼", "询问投递方式") else "",
    )


def map_fields(fields, p, resume):
    result = []
    for raw in fields:
        item = {"label": raw} if isinstance(raw, str) else raw
        label = item["label"].strip()
        protected = re.search(
            r"密码|口令|验证码|password|access code|签证|民族|性别|身份|授权|隐私|残疾|声明|背调|背景调查|同意|国籍|政治|种族|护照|visa|citizen|sponsor|ethnic|hispanic|latino|pronouns|gender|race|disabil|consent|authori|legal|veteran|background|privacy|passport|demographic|agree|certify",
            label,
            re.I,
        )
        exam = re.search(
            r"测评|测试题|独立完成|assessment|personality test", label, re.I
        )
        key = next(
            (
                k
                for pat, k in [
                    ("姓名|full name|name", "name"),
                    ("邮箱|电子邮件|e-?mail", "email"),
                    ("电话|手机|phone", "phone"),
                    ("学校|school|university", "school"),
                    (
                        "毕业时间|graduation date|.*expected graduation date[?]?",
                        "graduation",
                    ),
                    ("学历|degree", "degree"),
                    ("专业|major", "major"),
                    ("简历|resume|cv|resume/cv", "resume"),
                    ("gpa", "gpa"),
                ]
                if re.fullmatch(pat, label.strip(" *＊：:"), re.I)
            ),
            "",
        )
        if protected or exam:
            key = ""
        value = resume if key == "resume" else p.get(key, "") if key else ""
        path = item.get("path", "")
        if not protected and not exam:
            if re.fullmatch(r"(education|work|projects)\.\d+\.\w+", path):
                group, i, k = path.split(".")
                key = path
                value = p[group][int(i)].get(k, "")
            if not key and label in p["answers"]:
                key = "answers"
                value = p["answers"][label]
        if item.get("options") and value not in item["options"]:
            value = ""
        result.append(
            dict(
                label=label,
                required=item.get("required", label.endswith("*")),
                type=item.get("type", "text"),
                step=item.get("step", 1),
                options=item.get("options", []),
                key=key,
                value=value,
                source="本人独立完成"
                if exam
                else "本人逐次确认"
                if protected
                else "答案库"
                if key == "answers"
                else "简历库"
                if key == "resume"
                else "档案"
                if key
                else "未知",
                confidence=0.95 if value else 0,
                confirm=True,
            )
        )
    return result

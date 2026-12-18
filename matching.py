"""Match role intent first, then compare JD duties with each active resume."""

import re

from vendor.keywords import keyword_in_text as has

SKILLS = {
    "需求与调研": "用户需求|客户调研|需求分析|需求调研|需求定义|用户调研|用户研究|用户访谈|竞品|需求设计|用户反馈",
    "产品设计": "PRD|原型|产品设计|交互|功能设计|功能定义|产品定义|产品方案",
    "落地迭代": "验收|迭代|灰度|上线|落地|交付",
    "提示词设计": "Prompt|提示词",
    "模型体验": "模型评测|评测|效果验证|回归|bad ?case|体验评估|对话调优|效果评估|评估标准|验收测试",
    "智能体": "智能体|Agent|MCP|工作流",
    "用户运营": "产品运营|内容运营|用户运营|社区运营|社媒运营|创作者运营|拉新|增长|留存|转化|用户沟通",
    "数据分析": "数据分析|复盘|漏斗|A/B|归因|数据迭代",
    "生成式创作": "AIGC|AI创作|AI图像|视频创作|生成式3D|AI内容创作|视频生成|AI视频|图像生成|数字人|创作工具|分镜",
    "硬件交互": "具身|机器人|智能硬件|消费硬件|传感器|可穿戴|智能手表|穿戴产品|车载|座舱|耳机|语音交互",
}


def match_role(job, cfg, options):
    title = job["title"]
    jd = job.get("duties") or job["jd"]
    text = title + " " + jd
    policy = cfg["intent"]
    compact = lambda s: re.sub(r"\s+", "", s)

    def hit(pattern, source=text):
        return bool(re.search(pattern, compact(source), re.I))

    product = hit(
        r"产品|productmanagementintern|productmanager|productintern|\bPM\b|策略运营|用户运营|创作者运营|AI运营|Agent运营",
        title,
    )
    if not product and hit(
        r"community(?:operations)?intern|creatoroperationsintern|usergrowthintern|社区调研实习|用户研究实习|海外运营|增长实习|增长运营|内容创意运营|AI创作运营|AI创意运营|海外AI内容创作者",
        title,
    ):
        product = hit(
            "社区运营|社区研究|用户研究|内容运营|用户增长|增长实验|用户互动|增长策略|用户访谈|用户反馈|用户转化|网站转化|测试AI.*工具|communityengagement|userfeedback",
            jd,
        )
    if hit("交互场景解决方案实习", title):
        product = hit("产品设计|产品方案", jd) and hit("需求|PRD", jd)
    if hit("内容运营|海外社媒运营|海外AI内容|海外新媒体运营", title) and not product:
        product = hit(
            "用户增长|增长实验|用户访谈|运营策略|用户反馈|用户转化|海外内容增长", jd
        )
    if job.get("role_type") in ("产品经理", "产品运营") and hit(
        "产品能力|需求分析|用户访谈|需求调研|产品迭代|产品设计|增长实验", jd
    ):
        product = True
    engineering = hit(
        r"工程师|产品工程|研发实习|算法实习|(?<!用户)(?<!人因)研究实习|开发实习|ProductEngineer|FDE|视觉设计|视频剪辑|内容制作",
        title,
    )
    hardware = hit(
        "具身|机器人|智能硬件|消费硬件|可穿戴|智能手表|穿戴产品|车载|座舱|耳机|智能眼镜|AI硬件|AI潮玩|影像体验"
    )
    creative = hit(
        "AIGC|AI创作|AI图像|视频创作|生成式3D|AI内容创作|视频生成|AI视频|图像生成|数字人|创作工具|文生图|文生视频"
    )
    ai = (
        bool(re.search(r"\bAI\b", text, re.I))
        or hit(r"(?<![a-z])AI(?![a-z])|大模型|智能体|Agent|LLM|生成式|多模态")
        or creative
    )
    # An optional productivity tool does not establish the product domain.
    if hit("AI应用探索", jd) and not hit(
        "AI方向|AI产品|AI策略|大模型产品|智能体|AI应用产品|Agent产品|人工智能产品|AIGC产品",
        text,
    ):
        ai = False
    big = any(has(k, job["company"]) for k in policy["companies"])
    track = (
        "硬件与具身产品" if hardware else "AIGC 产品" if creative else "AI 产品与运营"
    )
    excluded = any(has(k, title) for k in policy["exclude"])
    reason = ""
    if (
        engineering
        or hit("工程师|算法研发", job.get("role_type", ""))
        or excluded
        or hit("模型训练|后训练实践|数据工程", jd)
        and not hit("产品经理|产品运营|产品实习生|策略运营实习生", title)
    ):
        reason = "以工程、研究或制作交付为主"
    elif not product or not (hardware or ai):
        reason = "缺少目标产品或运营职责"
    elif track not in policy["tracks"]:
        reason = "不在当前意向方向"
    elif hit("注册文档|注册资料|复制发布至|复制粘贴发布", jd) or hit(
        "达人及代理|投放执行|线索增长", jd
    ):
        reason = "主要工作偏注册材料或营销执行"
    elif hit("前后端开发与部署|独立完成前后端|负责模型训练", jd):
        reason = "包含开发部署或训练硬要求"
    if not reason and not hit("实习|intern", title) and not hit("实习|intern", jd):
        reason = "实习性质待确认"
    duties = {key: pattern for key, pattern in SKILLS.items() if hit(pattern, jd)}

    def evidence(resume):
        content = resume.get("content", "")
        found = []
        for key, pattern in duties.items():
            term = re.search(pattern, compact(jd), re.I)[0]
            m = re.search(re.escape(term), compact(content), re.I) or re.search(
                pattern, compact(content), re.I
            )
            if m:
                found.append(
                    {
                        "skill": key,
                        "jd": term,
                        "resume": m[0],
                        "context": compact(content)[
                            max(0, m.start() - 15) : m.end() + 24
                        ],
                    }
                )
        return found

    ranked = [(r, evidence(r)) for r in options]
    chosen, proof = max(
        ranked,
        key=lambda x: (len(x[1]), sum(has(k, text) for k in x[0]["tags"])),
        default=({}, []),
    )
    missing = [k for k in duties if k not in {e["skill"] for e in proof}]
    keywords = [k for k in cfg["keywords"] if has(k, text)]
    return dict(
        track=track,
        priority=big,
        reason=reason,
        evidence=proof,
        missing=missing,
        keywords=keywords,
        resume=chosen.get("file", ""),
    )


def company_for(label, companies):
    # Only an explicit employer or a delimited team name can own an opening.
    def key(value):
        return re.sub(r"\s+", "", value).casefold()

    parts = re.split(r"[\s·/／（(|—-]+", label.strip())
    for n in range(len(parts), 0, -1):
        prefix = key("".join(parts[:n]))
        if prefix in {"", "ai", "aigc", "app", "科技", "产品", "智能", "大模型"}:
            continue
        owners = [
            c["name"]
            for c in companies
            if any(
                key(alias) == prefix
                for alias in [c["name"], *(c.get("aliases") or [])]
                if isinstance(alias, str)
            )
        ]
        if owners:
            return owners[0] if len(owners) == 1 else None
    return None

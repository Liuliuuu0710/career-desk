# 开源选型记录 · 2026-12-18

## 决策

以 Career Ops 的任务分解为工作流参考，直接使用它的 ATS 域名识别器。编排继续交给 Codex 和已有渠道技能。中文关键词匹配直接取自 job-hunter-skill。小红书沿用现有 MCP 和本机 OCR，继任筛选参考 xhs-mianjing。用本地 SQLite 保留一套事实、审批和回执。浏览器、邮件和模型都留在授权的会话中。本地网页仅做分析、编辑、交接和登记。

下表链接固定到实际检查的提交。星数取 GitHub 页面显示的近似值，REST 匿名接口限流。日期是默认分支浅克隆的末次提交，包含文档更新，不能用来推断长期提交频率。测试列是 git 跟踪文件名按 test_*.py、_test.、.test.[tjm]、.spec.[tjm] 等匹配的数量，含辅助文件，非覆盖率。未进行完整 CI、线上账号投递或依赖安全审计。A 直接用，B 独立接入，C Fork，D 仅借鉴，E 排除。没有选 C，全量维护分叉的成本高于模块收益。

|项目与源码快照|星数|最近提交|许可|测试文件|整库 / 模块与成本|
|---|---:|---|---|---:|---|
|[career-ops-hq/career-ops](https://github.com/career-ops-hq/career-ops/tree/52bd0fcc26db13c994eae6990c781c9ea44d79a0)|89.2k|2026-12-17|MIT|2576|B / A 域名，低|
|[neonwatty/job-apply-plugin](https://github.com/neonwatty/job-apply-plugin/tree/d5e0c28c9a456fd1dd0360555f4eabc8174d5051)|150|2026-12-08|MIT|423|B / B 表单审查，中|
|[shengjidaguai-china/BossHunter](https://github.com/shengjidaguai-china/BossHunter/tree/df394808292bf07c05cf23a2bed5fde8aa484f56)|2k|2026-12-16|PolyForm NC 1.0.0|98|D / D 访问预算，高|
|[Ocyss/boss-helper](https://github.com/Ocyss/boss-helper/tree/59494d7cdfba9b88d896c5a335272020250e9a3b)|2.7k|2026-11-18|MIT|1|E / D 筛选体验，高|
|[DaKheera47/job-ops](https://github.com/DaKheera47/job-ops/tree/476514cd1d1f5e0bfc96eae229d9c64d7f720977)|4.3k|2026-12-02|AGPLv3 + Commons Clause|319|D / D 流水线，高|
|[Gsync/jobsync](https://github.com/Gsync/jobsync/tree/a72fc85c9af2cbfd393e287114b065f966e15427)|1.6k|2026-12-01|MIT|407|B / B 独立 CRM，高|
|[Lucaswangzcx/job-hunter-skill](https://github.com/Lucaswangzcx/job-hunter-skill/tree/4c836f29b2b16d19f7b4edaa8c5dda0857674785)|8|2026-04-25|MIT|1|B / A 匹配，低|
|[yxl-hub/xhs-mianjing](https://github.com/yxl-hub/xhs-mianjing/tree/6ada9cc2f6b71fe4f99ff99b6d63099b612408fe)|0|2026-07-09|MIT|0|B / D 继任规则，低|
|[l-umos/AI-Job-Copilot](https://github.com/l-umos/AI-Job-Copilot/tree/5e4614a08bbdc8f8b30996075368b84f6cd9a3e7)|1|2026-08-22|未找到明确许可|0|E / D 交互，高|
|[russeell/jobfindsme](https://github.com/russeell/jobfindsme/tree/928bf9e4e2efb2633bd93b65949a528d4c137d98)|33|2026-12-13|MIT|126|D / D 回执状态，高|
|[speedyapply/JobSpy](https://github.com/speedyapply/JobSpy/tree/c1be997b61d6acefec8328f5f56c968ceef7e28a)|5.1k|2026-11-20|MIT|0|B / B 只读源，中|

## 源码与运行证据

1. **Career Ops** 的 .codex-plugin/plugin.json 和 .agents/skills/career-ops/SKILL.md 提供 Codex 入口。precheck-duplicate.mjs 区分职位编号、母公司及近似标题，依赖其 tracker 和路径约定。jd-similarity.mjs 只建议简历复用。整套接管将带来第二套档案、跟踪文件及评分。ats-vendor.mjs 无网络、无外部依赖，可直接在网页调用。Node 24 临时目录隔离下运行 tests/ats-vendor-tenant-hosts.test.mjs 和两份 jd-similarity 测试，31/31 通过。
2. **Job Apply Plugin** 有 Codex 插件、answer-memory 和 job-apply 等 Skill。src/final-action-policy/authorization.ts 核对规则、表单、简历和敏感答案版本，也能发放自动提交租约。scripts/job_apply_form_readiness.py 只验证观察包，不能证明页面真实、字段已填或提交成功。tests/test_job_apply_form_readiness.py 的 12 个 Greenhouse 夹具测试通过，Node 模型时间与摘要冒烟通过。将来可在隔离环境适配其只读观察协议。现有工作区、锁和许可模型不适合直接接管中文填表或开放自动提交。
3. **BossHunter** 的 src/bosshunter/agent_api.py 限定偏好写入，platform_safety.py 用 SQLite 持久化访问上限与暂停锁，另有 browser、executor 和 Skill。最近增加鱼泡采集。浏览器生命周期与本地库深度绑定。147 个 Python 文件语法通过。非商业限制，完全不引入代码。
4. **boss-helper** 的 src/entrypoints/boss/delivery.ts 依赖扩展任务系统及 requests.ts 的站点令牌和接口，含本地去重。仅检查 TS 转换，不运行扩展。即使 MIT 也排除其请求及发送路径。
5. **job-ops** 的 orchestrator/src/server/pipeline/orchestrator.ts 串联发现、打分、租户上下文、数据库和人工处理，涉及多个抓取器及服务。TS 转换通过。Commons Clause 限制以其主要价值销售软件或服务，另有 AGPL 网络使用义务，不抽取代码。
6. **JobSync** 的 src/app/api/mcp/route.ts 有令牌认证、生产默认关闭、增查改岗位、批量匹配、问题和简历审查。src/lib/mcp/rate-limit.ts 是进程内计数。prisma/schema.prisma 需要 PostgreSQL，Job 只有单个 jobSourceId。面试、联系人、任务有实体，但所查 MCP 路由没有一次审批、执行锁、回执或多源关联写入。路由 TS 转换通过，本机未发现 Docker，未部署。作为独立看板可行，直接取代本地账本会丢失约束。今后若切换，以迁移或单向投影接入，禁止双主写入。
7. **job-hunter-skill** 的 shared.py 包含匹配、JSON 日志、浏览器连接和模型调用。boss_apply.py 与 sxs_apply.py 依赖 DrissionPage，含实际点击。临时 HOME 下 unittest 14/14 通过。只提取 normalize_text、compact_match_text 和 keyword_in_text，隔离账号和调试端口。
8. **xhs-mianjing** 实体是 Skill、references/jiren.md 等筛选说明及安装脚本，依赖外部 xhs-cli。安装脚本 bash -n 通过。参考继任真实性、联系方式和风险分层，保留现有 MCP，不导入浏览器 Cookie。没有内置邮件或 CRM。
9. **AI-Job-Copilot** 的 content/boss.js 和 shixiseng.js 在扩展存储记录页面信息，ai/deepseek.js 使用本机扩展存储的 Key 调用远程模型。boss.js 语法通过。未找到授权文件，排除代码与用户资料转发。
10. **jobfindsme** 在 apps/desktop/main/applications/boss-application.ts 已区分预览、上传、招呼核验和简历核验，依赖桌面页面对象、后端及 Python 本地存储。164 个 Python 文件语法和 TS transform 通过。项目已声明归档，重构为 Skill 只是计划。
11. **JobSpy** 的 jobspy/__init__.py 聚合多源结果，jobspy/mcp.py 实现可选 MCP，records.py 可导出。39 个 Python 文件语法通过。未执行采集。未来逐源检查服务许可，仅在获准后启用独立发现接口，不借用私有接口。

## 维护与权限

未在上述仓库的 Markdown、TS、Python 中检出 ego-browser 或 ego(lite) 的明确适配。本机也未找到相应程序，不能声称兼容。Skill 的文本、MCP 的结构化数据可通过调用者转换，扩展、调试端口和 Electron 页面对象不能直接互换。未注明原生 Codex 或 MCP 的项目不假定有相应支持。语法检查只说明文件可解析，未验证应用启动或第三方登录。

MIT 片段与许可证一并保存在 vendor。升级时复查上游许可、提交差异和离线测试，避免自动跟踪默认分支。网站访问权限和依赖许可需分别评估。本地自研范围限定为多来源关联、真实经历路由、中英文表单草稿、人工审批、证据状态机与最小管理页。新模型通过会话编辑草稿，不从网页加载不可信脚本。禁止导入账号凭据、自动绕过风控、未知结果重试。

# 本地接口与渠道接入

## 运行边界

服务仅绑定 127.0.0.1。浏览器 GET /state 返回本地工作区，GET /export.csv 导出申请及邮件，GET /resume/文件名 校验摘要后读取 PDF。POST /action 只接受同源 application/json。仅供本人受信任的本机环境，没有多用户鉴权。禁止端口转发。客户端不保存账号或模型密钥。浏览器插件和同一系统用户仍可访问本地数据。

## 数据与动作

- inbox 传 text，可带 name 和裸 Base64 file，返回收件编号。上传限约 16 MB，PDF 最多读取前 20 页。extract 处理标签、正文、邮件主题、城市和来源。OCR 可能误识别邮箱。只有链接时保存线索，交给项目 Skill 读取。
- add 传 inbox 编号和 job。必需 company、title、jd、channel。可选 url、city、team、external_id、contact、email、subject_rule、risks 数组、blocked、closed。返回申请编号。岗位与来源分离，强匹配共用岗位，弱匹配须 resolve 选择目标岗位编号或 0 表示独立。
- map 传 fields 和 resume。fields 是标签列表，或含 label、type、step、options、path 的对象数组。路径如 work.1.company、education.0.end、projects.0.name。控件类型用于保留表单结构，日期格式、选项与多步跳转由浏览器操作者核实。返回的建议逐项确认，敏感字段保持空白。
- edit、hold、reject、approve、resolve、claim、receipt、resume 均需 id 和当前 updated。edit 允许 body、subject、attachment、form。approve 须用户亲自确认。batch 的 items 为明确的编号和修订列表，任一不通过全部回滚。审核绑定来源、正文、附件摘要、表单、配置和档案，24 小时有效。claim 必须有 preflight，执行前切至待核验。receipt 的 proof 和 verified 由本人在平台核验后填写，明确失败另设 failed。手填是人工声明，不能替代平台查询。
- note 记录 kind、text、id、date。register 注册 PDF，含版本、市场、语言和空格分隔标签。save 管理配置、档案、简历索引及目标公司。backup 保存可恢复目录。delete 支持收件项和反馈，历史凭证独立保存。
- 数据库 user_version 2。schema.sql 创建岗位、来源、申请材料与状态、审批、证据、事件、反馈、面试、收件及邮件记录。联系人内嵌在来源和消息，增设独立联系人表时可按 sources.id 关联。公司和候选人资料单独存放于私有 JSON。

## Codex 会话交接

项目根目录下使用标准输入输出，避免在命令行参数中放个人信息。不要把人员资料或输出写进普通日志。

```sh
python3 bridge.py inbox
python3 bridge.py queue
python3 bridge.py add 处理中的收件编号 < 私有岗位文件.json
python3 bridge.py sync < 私有同步文件.json
```

只在用户授权且实时查重后执行 python3 bridge.py claim 编号 --preflight 核验依据。成功返回一次性材料包，外部服务仍需单独调用。Gmail 发送后重新读取原消息，核对正文，再将 Gmail 元数据通过标准输入交给 python3 bridge.py verify-mail 编号。校验 SENT、地址、抄送、主题、时间、附件名称与大小、已批准文件摘要和消息 ID。该接口信任调用方提供的 Gmail 结果，不能独立证明远端内容。异常时保持待核验。网页领取与 CLI 领取二选一。

sync 输入为包含 sent、replies 数组的 JSON。已发项字段为 id、thread_id、date、to 地址数组、subject、files（文件名与字节数对）。来信为 id、thread_id、date、from_、snippet。仅导入已知会话，按消息 ID 幂等。verify-mail 直接使用 Gmail MCP 的 id、thread_id、email_ts、labels、to、cc、bcc、subject、attachments 原字段。

## 扩展

在 adapters.py 通过 register 注册域名、动作、核验证据和 Provider。自定义提取器将页面转为 job 并调用 add，避免把选择器放进核心。美国表单测试见 tests/test_workflow.py 的 test_mock_us 和 test_forms。未来可单独注册 LinkedIn Jobs，不启用人脉采集。新简历需明确对应市场与语言。配置中的 Provider 名称仅描述会话交接，不会安装插件。更换浏览器、邮件或模型时只需替换交接端并保持相同结构，禁止跳过审核或无证据自动成功。

## 浏览器与演练

安装使用 [CitroLabs 官方 ego lite](https://github.com/citrolabs/ego-lite/tree/aa6659c/skills/ego-browser)，保留系统签名检查。首次设置由本人在浏览器中完成，不需要导入其他浏览器资料。适配器优先使用 ~/.local/bin/ego-browser，也会查找 PATH。运行 python3 ego.py 或在设置页检测。已连接只代表 Node.js 运行环境可用，不代表招聘网站已登录。升级后先运行 ~/.local/bin/ego-browser skill 核对实际 API。

- python3 bridge.py preview 编号 对应 POST /action 的 preview。只读检查已保存版本，在内存组装并重新解析 MIME，逐一比对地址、标题、正文、附件名和二进制摘要。无邮件传输、无远程草稿、无授权变化。历史索引不完整时仍须实时检查。
- python3 bridge.py inspect 编号 对应 inspect，网页调用附带 updated。只向 ego 传白名单中的公开 HTTPS 职位地址。脚本读取可见正文与控件标签，不读取输入值、不填表、不上传、不操作提交按钮。字段在本机映射。登录、验证和控制权变动需交还用户。动态页面若无法定位入口，应在现有授权浏览器手工核读。不得将页面文字命中当作投递成功。
- python3 bridge.py verify-site 编号 从标准输入接收平台核验结果。提交 url、company、title、contact、action、attachment、带时区的 at、account_checked、result、proof。result 按动作选择「消息已送达」「已投递」「申请已提交」或「简历已发送」。使用已核对的平台唯一编号或回执定位信息作为 proof，禁止带登录参数。该接口验证字段和批准快照，真实性仍由操作人对照平台核查。回执不明时保持待核验。
- 小红书优先用 ego lite，支持 www.xiaohongshu.com 和 www.rednote.com 的 /explore/ 加 24 位小写十六进制编号。原站跳转只接受 rednote 同编号。短链先由本人或授权浏览器核对，勿保留查询参数。只读正文不含评论，图片、置顶评论及一帖多岗的邮箱对应关系仍需单独核对。登录或验证交还本人，链接失效不能当作已下线。MCP 是可选连接，健康检查成功不代表登录有效。仅在确认本机已有服务配置、端口空闲且当前连接不可用时，从原有工作目录恢复原服务并仅绑定 127.0.0.1。不要复制 Cookie、读取令牌或把登录状态加入本项目。Gmail 与小红书 MCP 由授权会话调用，本地网页不直接访问这些连接。

## 意向匹配与账号

启用配置中的 intent 后，tracks 选择 AI 产品与运营、硬件与具身产品、AIGC 产品。companies 是优先公司的名称片段，exclude 用于排除职位名。关键词参与排序，岗位职责与当前市场、语言下启用的简历正文逐项比对。同类词给部分分，详情展示命中原文，不能据此推断熟练程度。六项权重对应方向、简历、关键词、公司、条件、成长。更新设置、档案或简历后，未批准记录重新匹配，已有文案和附件保持原样。分数用于排序，不能视为录用概率。

入口受限、需查重、条件冲突、证据不足的记录单列待核实。来源 verify 字段记录扫码、抄送等限制，不能直接审批。暂缓或移除后可用 restore 恢复至待审批，旧批准不会恢复。首页只统计本地收录范围。

设置 gmail_account 后，先在授权会话中调用 Gmail get_profile 核对邮箱。bridge.py sync 的输入增加顶层 account，verify-mail 使用原消息的 from_。本地只索引求职相关元数据，不持有 OAuth 凭据，不会自行轮询邮箱。旧版 server.py sync 需在两个输入文件后追加已核验账号。

## 目标公司与打招呼

- openings 传 company。从本机目标公司配置打开兼容列表，读取可见职位并翻页去重，再接上本机待核对记录。listed 是当前列表识别到的直链数，fresh 为此前未记录的链接数，两者都不代表在招总数。无直链的动态列表只能复核已有记录。关闭进度窗口后不再读取下一条。
- capture 传 company 和 url，支持本地配置的招聘域名和指定详情路径，以及实习僧详情链接。核对站点、路径、正文和投递入口，已投递或关闭优先，新增记录按意向匹配，保存 checked_at 和 opening。按 URL 排重，标题或正文变化时保留原材料。浏览器读取不点击申请。
- greeting 传 id，返回个人档案生成的站内招呼备选。已按岗位另行撰写的版本优先显示。编辑和换稿都只更改编辑框，保存回到待审批，用户确认单独执行。

## 站内首条招呼的选材和更新

原流程用全文命中次数挑一个项目，再用第一个匹配的词拼接假设性方案。团队介绍、加分项和实际职责混在一起，导致跟拍岗套用视频生成方案。旧材料落库后不再生成，页面又把新建议放在正文下方，所以复制和确认仍然使用旧稿。

新建 BOSS 岗位时，crm.greeting_plan 将岗位标题、实际职责、任职要求分别交给 greetings.compose。通用词低权重，优先具体场景。可在私有工作区的 greeting_examples.json 维护按场景撰写的经历。每条含 needs（岗位场景短语数组）、proof（简历原词数组）、body（本人事实），可加 detail（与任务的联系）和 ask（收尾）。没有按公司或岗位编号分支。必须在同一启用简历中命中全部 proof，按语言与市场隔离。原词命中只能校验选材，不能自动证明整句话，撰写时仍须逐项核对个人贡献和团队结果。没有可用素材时回退到个人档案，不能推断数据、时间或能力。私有素材随本机备份保存，不随试用包发布。

新稿默认写入 material.body。greeting 查询使用当前档案重新计算，返回正文、短版、来源和命中词，不执行写入。后续重算匹配仅更新分析，手改稿仍保留，重新生成和保存分开。审批和执行各自独立。

## 本机招聘目录与岗位复核

目标公司保存在本机 companies.json。新工作区为空。用户自行添加公司、别名和网址。openings 仅查询本机名单，platform=true 时以公司名查询实习僧。pages 为已读页数，total 为去重卡片数，stop 区分末页、单页、上限、重复、超时和空列表。没有读取到链接不代表没有岗位。capture 也支持不含查询参数的实习僧详情地址，检查公司卡片、截止日期、岗位正文和投递按钮，关闭和已投递提示优先。拒绝时保留原始记录供核查。

winter 仅用于招聘方明确写明的寒假或冬季实习。remote_scope 记录工作地点限制，不能推断签证、到岗资格或可在任意地点办公。deadline 按上海日期判断。公司下暂无在招岗位时仍可保留关注并编辑本地咨询草稿。

import { atsVendorOf } from '/ats.mjs'
const $ = (s) => document.querySelector(s),
  page = $('section'),
  dlg = $('dialog')
const h = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => '&#' + c.charCodeAt(0) + ';')
const pretty = (v) => h(JSON.stringify(v, null, 2)),
  when = (v) => new Date(v).toLocaleString('zh-CN', { hour12: false })
const btn = (op, title, id = '', cls = '') =>
  `<button class="${cls}" data-op="${op}" data-id="${h(id)}">${h(title)}</button>`
const tag = (v) => `<span class="badge">${h(v)}</span>`,
  muted = (t) => `<p class="muted">${h(t)}</p>`
const box = (title, s) => `<div class="box"><h2>${h(title)}</h2>${s || muted('暂无记录')}</div>`
const input = (key, title, val = '') => `<label>${h(title)}<input id="${key}" value="${h(val)}"></label>`
const area = (key, val = '', n = 5) => `<textarea id="${key}" rows="${n}">${h(val)}</textarea>`
const options = (arr, v) =>
  arr.map((x) => `<option ${v === x ? 'selected' : ''}>${h(x)}</option>`).join('')
const link = (url, label) =>
  String(url).startsWith('/resume/') || /^https?:\/\//i.test(url)
    ? `<a target="_blank" rel="noopener noreferrer" href="${h(url)}">${h(label)}</a>`
    : ''
const tabs = [
  '总览',
  '收件箱',
  '岗位池',
  '审批队列',
  '投递记录',
  '数据分析',
  '面试',
  '消息',
  '目标公司',
  '个人档案',
  '设置',
]
let S,
  tab = '总览',
  current,
  activeInbox,
  query = '',
  toastTimer
const val = (id) => $('#' + id).value.trim()
const app = (id) => S.apps.find((a) => a.id == id)
function modal(s) {
  $('article').innerHTML = s
  if (!dlg.open) dlg.showModal()
  dlg.scrollTop = 0
}
function toast(s) {
  const t = $('#toast')
  t.textContent = s
  t.hidden = false
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (t.hidden = true), 4000)
}
async function call(op, params = {}) {
  const r = await fetch('/action', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...params, op }),
  })
  const data = await r.json()
  if (!r.ok) throw Error(data.error)
  return data
}
async function refresh() {
  S = await (await fetch('/state')).json()
  render()
}
const expired = (j) =>
  Boolean(
    j.deadline && j.deadline < new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' }),
  )
const reason = (a) =>
  expired(a.payload)
    ? '已过截止日期'
    : a.payload.closed
      ? '岗位关闭'
      : a.payload.blocked
        ? a.payload.verify || '入口受限，需核实完整岗位'
        : a.payload.verify ||
          a.analysis.match?.review ||
          (a.analysis.possible_duplicates?.length ? '需查重' : '')
const group = (a) =>
  a.status === '已拒绝'
    ? '已移除'
    : a.status === '暂缓'
      ? '暂缓'
      : a.status !== '待审批'
        ? '已处理'
        : reason(a)
          ? '待核实'
          : '推荐'
const pending = (a) => group(a) === '推荐' || ['已批准', '待核验', '操作失败'].includes(a.status)
const byScore = (a, b) => b.analysis.score - a.analysis.score
const overlooked = (a) => {
  const j = a.payload,
    m = a.analysis.match
  return (
    a.status === '待审批' &&
    !j.closed &&
    !expired(j) &&
    !j.blocked &&
    !a.analysis.possible_duplicates?.length &&
    !m?.reason &&
    m?.evidence?.length >= 2 &&
    !a.analysis.checks?.['毕业届别']?.startsWith('届别不符') &&
    (j.mode ||
      S.companies.some((c) => c.name === a.target && c.sector === '跨境 AI') ||
      /出海|海外用户|美国市场|海外增长|US remote/i.test(j.jd))
  )
}
const deepOrder = (a, b) => Number(!!b.payload.mode) - Number(!!a.payload.mode) || byScore(a, b)
const jobLabels = (j) =>
  [j.winter ? '寒假实习' : '', j.remote_scope, j.deadline ? '截止 ' + j.deadline : '']
    .filter(Boolean)
    .map(tag)
    .join(' ')
const companyLink = (c) => (c.unverified ? '' : link(c.url, c.entry || '招聘入口'))
const applied = (e) =>
  ['已邮件投递', '已站内投递', '网申已提交', '已发送简历', '已提交'].includes(e.status)
function row(a, b = '') {
  return `<div class="row"><div>${a}</div>${b}</div>`
}
function job(a, mini = false) {
  const j = a.payload,
    m = a.analysis
  return row(
    `<h3>${h(a.title)}</h3>${jobLabels(j)}${overlooked(a) ? tag('值得深挖') : ''}${Object.keys(a.prior_mail || {}).length ? tag('同地址有已发邮件') : ''}${muted([a.company, j.mode || j.city || '城市未知', j.channel].join(' · '))}${muted([m.match?.track, ...m.reasons.slice(0, 3)].filter(Boolean).join(' · '))}${reason(a) ? tag(reason(a)) : ''}${m.risks.some((r) => /重复|历史邮件/.test(r)) ? tag('需查重') : ''}`,
    `<span class="grade">${m.grade} ${m.score}</span>${mini ? '' : tag(a.status)}${btn('view', mini ? '查看' : '详情', a.id, 'compact')}${a.status === '待审批' ? btn('dismiss', '不合适', a.id, 'compact') : ''}`,
  )
}
function companyJobs(jobs) {
  const matches = jobs.filter((a) => group(a) === '推荐' && a.status !== '岗位关闭')
  const rest = jobs.filter((a) => !matches.includes(a))
  const item = (a) => {
    const j = a.payload,
      m = a.analysis.match
    const status = j.checked_at
      ? when(j.checked_at) + ' 核对 · ' + (j.opening || '来源待复核')
      : '尚未复核在招状态'
    return (
      '<div class="companyJob">' +
      btn('view', a.title, a.id, 'compact') +
      jobLabels(j) +
      ' ' +
      tag(
        group(a) === '推荐' ? a.analysis.score + ' 分' : a.status === '岗位关闭' ? '已关闭' : group(a),
      ) +
      muted([j.team, j.mode || a.city, j.channel, status].filter(Boolean).join(' · ')) +
      muted(
        m?.evidence
          ?.slice(0, 3)
          .map((x) => x.skill)
          .join(' · ') || reason(a),
      ) +
      (a.status === '岗位关闭' ? '' : link(j.url, '职位原文')) +
      '</div>'
    )
  }
  return (
    matches.map(item).join('') +
    (rest.length
      ? '<details><summary>待核实及历史 · ' +
        rest.length +
        '</summary>' +
        rest.map(item).join('') +
        '</details>'
      : '')
  )
}
function render() {
  $('#profile').textContent = S.settings.active + '　/　' + new Date().toLocaleDateString('zh-CN')
  $('h1').textContent = tab
  $('nav').innerHTML = tabs
    .map(
      (x, i) =>
        (i === 5 ? '<small>跟进与复盘</small>' : i === 9 ? '<small>工作区</small>' : '') +
        `<button data-tab="${x}" class="${tab === x ? 'active' : ''}"><i>${['◫', '↓', '◇', '✓', '↗', '▥', '◷', '✉', '▦', '◎', '⚙'][i]}</i>${x}</button>`,
    )
    .join('')
  if (!S.candidate.name) {
    $('h1').textContent = '建立你的求职档案'
    page.innerHTML = box(
      '第一步 · 基本信息',
      muted('资料保存在本机。用于匹配岗位和起草文案，保存不会外发。') +
        '<div class="cols">' +
        [
          ['name', '姓名'],
          ['email', '求职邮箱'],
          ['school', '学校'],
          ['major', '专业'],
          ['degree', '学历'],
          ['graduation', '毕业时间（如 2028-06）'],
          ['start', '可到岗时间'],
          ['days', '每周可出勤天数'],
          ['months', '可实习月数'],
          ['skills', '技能和关键词，逗号分隔'],
        ]
          .map(([k, t]) => input(k, t))
          .join('') +
        '</div>' +
        input('intro', '一句话介绍自己') +
        '<label>代表经历 · 请写清你负责的部分' +
        area('summary', '', 3) +
        '</label>' +
        btn('setup', '保存并选择简历', '', 'primary'),
    )
    return
  }
  const queue = S.apps.filter(pending),
    sent = S.evidence.filter(applied),
    notes = S.feedback
  const counts = [
    ['已收录岗位', S.jobs.length],
    ['待审批', queue.filter((a) => a.status === '待审批' && !a.payload.blocked).length],
    ['已投递', new Set(sent.map((e) => app(e.aid).job)).size],
    ['实质回复', new Set(notes.filter((n) => n.kind === '招聘方回复').map((n) => n.aid)).size],
    ['面试', new Set(S.interviews.map((i) => i.aid)).size],
    ['Offer', new Set(notes.filter((n) => n.kind === 'Offer').map((n) => n.aid)).size],
  ]
  const stats =
    '<div class="stats">' +
    counts.map(([k, n]) => `<div class="stat"><small>${k}</small><strong>${n}</strong></div>`).join('') +
    '</div>'
  const recent = S.events
    .slice(0, 6)
    .map((e) => row(tag(e.status) + ' ' + h(app(e.aid)?.company || '') + muted(when(e.at))))
    .join('')
  if (tab === '总览')
    page.innerHTML =
      (!S.resumes.some((r) => r.active)
        ? box(
            '再完成两步，开始匹配',
            muted('选择本机 PDF，核对求职方向，再从收件箱添加招聘信息。') +
              btn('upload', '选择简历', '', 'primary') +
              btn('intent', '选择求职方向'),
          )
        : '') +
      stats +
      muted('仅统计本地已收录岗位，各平台尚未搜全。审核后移至审批队列，已移除项可在岗位池恢复。') +
      muted(
        ['BOSS直聘', '实习僧', '企业官网', '小红书']
          .map((c) => {
            const rows = S.apps.filter((a) => a.payload.channel === c)
            return (
              c +
              ' ' +
              new Set(rows.map((a) => a.job)).size +
              ' 岗 · 推荐 ' +
              rows.filter((a) => group(a) === '推荐').length
            )
          })
          .join('　'),
      ) +
      '<br><div class="grid">' +
      box(
        '优先审核 · ' + queue.filter((a) => group(a) === '推荐').length,
        queue
          .filter((a) => group(a) === '推荐')
          .sort(byScore)
          .map((a) => job(a, true))
          .join(''),
      ) +
      '<div>' +
      box(
        '值得深挖 · ' + S.apps.filter(overlooked).length,
        muted('跨境 AI 产品与运营 · 至少两项简历依据，工作地点与资格单独核对。') +
          S.apps
            .filter(overlooked)
            .sort(deepOrder)
            .slice(0, 4)
            .map((a) =>
              row(
                '<b>' +
                  h(a.company) +
                  '</b>' +
                  muted([a.title, a.payload.mode].filter(Boolean).join(' · ')),
                btn('view', '查看', a.id, 'compact'),
              ),
            )
            .join('') +
          btn('explore', '查看全部潜力岗位') +
          ' <a href="/?page=companies&focus=global">跨境 AI 关注清单</a>',
      ) +
      box(
        '待办',
        row('待整理资料', tag(S.inbox.filter((i) => !i.aid).length)) +
          row('待核实', btn('unverified', S.apps.filter((a) => group(a) === '待核实').length + ' 条')) +
          row('待核验', tag(queue.filter((a) => a.status === '待核验').length)) +
          row('Gmail 求职相关已发邮件', btn('history', S.mail.length + ' 封')) +
          row('邮件回执', tag(S.messages.filter((m) => m.kind === '收件回执').length)),
      ) +
      '</div></div>' +
      box('最近动态', recent)
  if (tab === '收件箱')
    page.innerHTML =
      box(
        '粘贴岗位、链接或求职指令',
        muted(
          '可附截图、PDF 或 Word。建议分行写「公司：」「岗位：」「城市：」。网页链接交由授权会话读取。',
        ) +
          area('text') +
          `<div class="tools"><input type="file" id="file">${btn('inbox', '识别并整理', '', 'primary')}</div>`,
      ) +
      box(
        '收件记录',
        S.inbox
          .map((i) =>
            row(
              h(i.content.slice(0, 75)) + muted(when(i.at)),
              btn(i.aid ? 'view' : 'parse', i.aid ? '查看岗位' : '补充信息', i.aid || i.id) +
                btn('del', '删除', i.id),
            ),
          )
          .join(''),
      )
  if (tab === '岗位池' || tab === '审批队列') {
    page.innerHTML = `<div class="tools"><input id="q" placeholder="公司、方向、城市、邮箱">${tab === '岗位池' ? '<select id="stage">' + options(['推荐', '值得深挖', '寒假实习', '跨境远程', '待核实', '暂缓', '已移除', '已处理', '全部状态']) + '</select>' : ''}<select id="ch">${options(['全部渠道', ...Object.keys(S.channels)])}</select><select id="grade">${options(['全部等级', 'S', 'A', 'B', 'C'])}</select>${tab === '审批队列' ? btn('batch', '审核选中项') : ''}</div><div class="box" id="list"></div>`
    function filter() {
      const seen = new Set()
      $('#list').innerHTML =
        (tab === '岗位池' ? [...S.apps].sort(val('stage') === '值得深挖' ? deepOrder : byScore) : queue)
          .filter(
            (a) =>
              (!$('#stage') ||
                val('stage') === '全部状态' ||
                val('stage') === group(a) ||
                (val('stage') === '值得深挖' && overlooked(a)) ||
                (a.status === '待审批' &&
                  !a.payload.closed &&
                  !expired(a.payload) &&
                  !a.payload.blocked &&
                  !a.analysis.match?.reason &&
                  ((val('stage') === '寒假实习' && a.payload.winter) ||
                    (val('stage') === '跨境远程' &&
                      a.payload.remote_scope &&
                      !a.payload.remote_scope.includes('现场'))))) &&
              (val('ch') === '全部渠道' || val('ch') === a.payload.channel) &&
              (val('grade') === '全部等级' || val('grade') === a.analysis.grade) &&
              JSON.stringify([a.payload, a.analysis.match])
                .toLowerCase()
                .includes(val('q').toLowerCase()),
          )
          .map((a) => {
            if (tab === '岗位池' && seen.has(a.job)) return ''
            seen.add(a.job)
            return (
              (tab === '审批队列' && a.status === '待审批' && !a.payload.blocked
                ? `<label><input type="checkbox" name="batch" value="${a.id}"> 选中 #${a.id}</label>`
                : '') + job(a)
            )
          })
          .join('') || muted('暂无匹配记录')
    }
    if ($('#stage')) $('#stage').oninput = filter
    for (let id of ['q', 'ch', 'grade']) $('#' + id).oninput = filter
    filter()
  }
  if (tab === '投递记录') {
    page.innerHTML =
      box(
        '本地申请与沟通',
        S.apps
          .filter((a) => !['待审批', '已批准', '暂缓', '已拒绝'].includes(a.status))
          .map((a) => job(a))
          .join(''),
      ) +
      box(
        'Gmail 已发送 · ' + (S.settings.gmail_account || '') + ' · ' + S.mail.length + ' 封',
        muted(
          S.mail_check
            ? '上次核对 ' +
                when(S.mail_check.checked) +
                ' · 从 ' +
                S.mail_check.since +
                ' 起检查 ' +
                S.mail_check.scanned +
                ' 封已发送邮件。更早的记录可能不全。'
            : '当前为本地索引，尚未核对同步范围。',
        ) +
          btn('mailGuide', '如何更新邮件') +
          muted('按实际发送时间从新到旧排列。邮件数包含跟进回复，与已投岗位分开统计。') +
          `<input id="q" placeholder="查找邮箱、岗位、附件" value="${h(query)}"><div id="history"></div>`,
      )
    const filter = () =>
      ($('#history').innerHTML =
        S.mail
          .filter((m) => JSON.stringify(m).toLowerCase().includes(val('q').toLowerCase()))
          .map((m) =>
            row(
              (m.role ? '<h3>' + h(m.role) + '</h3>' : '') +
                link(
                  'https://mail.google.com/mail/?authuser=' +
                    encodeURIComponent(S.settings.gmail_account || '0') +
                    '#sent/' +
                    encodeURIComponent(m.thread || m.id),
                  m.subject || '无主题',
                ) +
                muted(when(m.at) + ' · ' + m.recipient) +
                muted(
                  JSON.parse(m.files)
                    .map((f) => f[0])
                    .join('、'),
                ),
              tag(m.status),
            ),
          )
          .join('') || muted('当前索引无匹配，发送前仍需搜索 Gmail'))
    $('#q').oninput = filter
    filter()
    query = ''
  }
  if (tab === '目标公司') {
    const companies = S.companies.slice().sort((a, b) => a.priority - b.priority)
    page.innerHTML = box(
      '关注清单 · ' + companies.length + ' 家',
      btn('company', '添加公司') +
        (companies.length ? '' : muted('清单仅保存在本机。先添加公司名称，招聘列表网址可以稍后补充。')) +
        '　<a href="/?page=winter">寒假实习</a>　<a href="/?page=remote">跨境远程</a>' +
        '<div class="tools"><select id="sector" aria-label="方向">' +
        options(['全部方向', ...new Set(companies.map((c) => c.sector).filter(Boolean))]) +
        '</select>' +
        input('companySearch', '搜索公司或品牌') +
        '</div>' +
        '<div id="companyRows"></div>',
    )
    const filter = () => {
      const q = val('companySearch').toLowerCase()
      $('#companyRows').innerHTML =
        companies
          .map((c) => {
            const names = [c.name, ...(Array.isArray(c.aliases) ? c.aliases : [])]
              .map((x) => String(x).trim().toLowerCase())
              .filter(Boolean)
            if (
              (val('sector') !== '全部方向' && c.sector !== val('sector')) ||
              !names.some((n) => n.replace(/\s/g, '').includes(q.replace(/\s/g, '')))
            )
              return ''
            const jobs = S.apps.filter((a) => group(a) !== '已移除' && a.target === c.name).sort(byScore)
            let host = ''
            try {
              host = new URL(c.url).hostname
            } catch {}
            const entry = host && companyLink(c)
            return row(
              '<h3>' +
                (entry ? link(c.url, c.name) : h(c.name)) +
                ' ' +
                tag('P' + c.priority) +
                (c.sector ? tag(c.sector) : '') +
                '</h3>' +
                muted(
                  [c.note, c.unverified || host, c.entry_checked && '入口复核 ' + c.entry_checked]
                    .filter(Boolean)
                    .join(' · '),
                ) +
                (c.campaign ? link(c.campaign, c.campaign_label) : '') +
                (c.platform_url
                  ? link(
                      c.platform_url,
                      c.platform_url.includes('/intern/') ? '实习僧原帖' : '实习僧企业页',
                    ) + '　'
                  : '') +
                btn('inquire', '联系招聘方', S.companies.indexOf(c), 'compact') +
                (jobs.length ? companyJobs(jobs) : muted('持续关注 · 暂无匹配岗位')) +
                (S.scannable.includes(c.name) ? btn('scan', '更新官网岗位', c.name, 'compact') : '') +
                (S.directory.includes(c.name)
                  ? btn('platformScan', '查实习僧', c.name, 'compact')
                  : '') +
                btn('capture', '补充职位链接', c.name, 'compact'),
              entry + btn('company', entry ? '编辑' : '补充入口', S.companies.indexOf(c), 'compact'),
            )
          })
          .join('') || muted('没有匹配的公司')
    }
    $('#sector').onchange = filter
    $('#companySearch').oninput = filter
    filter()
  }
  if (tab === '消息')
    page.innerHTML =
      box(
        '建议跟进 · 满 7 天无回复',
        sent
          .filter((e) => Date.now() - Date.parse(e.at) > 7 * 86400000 && app(e.aid).status === e.status)
          .map((e) =>
            row(
              h(app(e.aid).company) + muted('先查看平台记录，确认仍在招聘后再决定是否跟进。'),
              btn('view', '查看', e.aid),
            ),
          )
          .join(''),
      ) +
      box(
        'Gmail · 同一会话来信 · 最新在前',
        S.messages
          .map((m) =>
            row(
              tag(m.kind) +
                ' ' +
                link('https://mail.google.com/mail/u/0/#all/' + m.thread, m.sender) +
                muted(when(m.at)) +
                h(m.content),
            ),
          )
          .join(''),
      ) +
      box(
        '跟进与反馈 · 最新在前',
        notes
          .map((n) =>
            row(
              tag(n.kind) + ' ' + h(app(n.aid)?.company) + muted(when(n.at)) + h(n.content),
              btn('forget', '删除', n.id),
            ),
          )
          .join(''),
      )
  if (tab === '面试')
    page.innerHTML =
      box(
        '面试安排 · 最新在前',
        S.interviews
          .map((i) => row(h(i.at) + ' · ' + h(i.detail), btn('view', app(i.aid).company, i.aid)))
          .join(''),
      ) +
      box(
        '面试准备',
        S.apps
          .map((a) => row(h(a.company) + muted(a.analysis.question), btn('view', '查看经历', a.id)))
          .join(''),
      )
  if (tab === '数据分析') {
    const rates = (key) => {
      const results = new Map()
      for (const e of sent) {
        const a = app(e.aid),
          label = key(a) || '待归类'
        if (!results.has(label)) results.set(label, { total: 0, reply: 0, interview: 0 })
        const r = results.get(label)
        r.total++
        if (notes.some((n) => n.aid === a.id && n.kind === '招聘方回复')) r.reply++
        if (S.interviews.some((i) => i.aid === a.id)) r.interview++
      }
      return [...results]
        .map(([k, r]) =>
          row(
            h(k) + muted('已投 ' + r.total),
            tag('回复 ' + Math.round((100 * r.reply) / r.total) + '%') +
              tag('面试 ' + Math.round((100 * r.interview) / r.total) + '%'),
          ),
        )
        .join('')
    }
    const groups = (entries, get) => {
      const m = new Map()
      for (const a of entries) {
        let k = get(a) || '未知'
        m.set(k, (m.get(k) || 0) + 1)
      }
      return [...m]
        .sort((a, b) => b[1] - a[1])
        .map(([k, n]) => row(h(k), tag(n)))
        .join('')
    }
    page.innerHTML =
      (!S.resumes.some((r) => r.active)
        ? box(
            '再完成两步，开始匹配',
            muted('选择本机 PDF，核对求职方向，再从收件箱添加招聘信息。') +
              btn('upload', '选择简历', '', 'primary') +
              btn('intent', '选择求职方向'),
          )
        : '') +
      stats +
      box(
        '渠道转化',
        rates((a) => a.payload.channel),
      ) +
      box(
        '简历转化',
        rates((a) => a.material.attachment),
      ) +
      box(
        '方向转化',
        rates((a) => a.analysis.reasons[0]),
      ) +
      box(
        '岗位来源（按来源计）',
        groups(S.apps, (a) => a.payload.channel),
      ) +
      box(
        '城市（按岗位计）',
        groups(S.jobs, (a) => a.city),
      ) +
      box(
        '已核验简历使用次数',
        groups(sent, (e) => app(e.aid).material.attachment),
      ) +
      box(
        '历史附件名称（未核验版本）',
        groups(S.mail, (m) => JSON.parse(m.files)[0]?.[0]),
      )
  }
  if (tab === '个人档案') {
    let p = S.candidate
    page.innerHTML =
      box(
        h(p.name + ' · ' + p.school),
        muted(p.major + ' · ' + p.graduation) +
          btn('config', '编辑档案、项目与答案库', 'candidate') +
          p.projects
            .map(
              (e) =>
                `<details><summary>${h(e.name)}</summary>${h(e.summary)}<pre>${pretty(e)}</pre></details>`,
            )
            .join('') +
          p.assets.map((u) => link(u, u)).join('<br>'),
      ) +
      box(
        '简历与版本',
        S.resumes
          .map((r) =>
            row(
              link('/resume/' + encodeURIComponent(r.file), r.file) +
                muted(r.market + ' · ' + r.lang + ' · ' + r.sha.slice(0, 12)),
              tag(r.active ? '可推荐' : '历史'),
            ),
          )
          .join('') +
          '<hr>' +
          btn('config', '管理版本', 'resumes') +
          btn('upload', '注册新简历'),
      )
  }
  if (tab === '设置')
    page.innerHTML =
      box(
        '求职配置',
        muted(
          '启用意向匹配后的权重依次为方向、简历证据、关键词、目标公司、条件、成长。保存后重新评估未处理岗位，已有文案与附件不变。',
        ) +
          btn('intent', '调整意向与关键词') +
          btn('config', '编辑配置与偏好', 'settings') +
          '<pre>' +
          pretty(S.settings.profiles[S.settings.active]) +
          '</pre>',
      ) +
      box(
        '数据安全',
        '<div class="tools"><a class="link" download="career.csv" href="/export.csv">导出 CSV</a>' +
          btn('backup', '创建本地备份') +
          '</div>' +
          muted('备份含简历和邮件元数据，请妥善保管。'),
      ) +
      box(
        '浏览器连接',
        btn('doctor', '检测 ego lite') + '<p id="ego-state" class="muted">仅检测命令行，不读取账号</p>',
      ) +
      box('渠道能力', '<pre>' + pretty(S.channels) + '</pre>')
}

function parse(id) {
  activeInbox = S.inbox.find((i) => i.id == id)
  const j = JSON.parse(activeInbox.parsed)
  if (j.intent === '查重') {
    query = j.email
    go('投递记录')
    return
  }
  if (j.intent === '搜索岗位') {
    modal(
      '<h2>已保存搜索任务</h2><pre>' +
        h(activeInbox.content) +
        '</pre>' +
        muted('在本项目的 Codex 会话中说「处理收件箱 #' + id + '」，即可使用授权渠道检索。'),
    )
    return
  }
  if (j.intent === '查看回复') {
    go('消息')
    return
  }
  modal(
    '<h2>' +
      h(j.intent) +
      '</h2>' +
      muted('请根据原文校正识别结果。只有链接或公司名时可保留在收件箱，交给 Codex 补读。') +
      `<div class="cols"><label>渠道<select id="channel">${options(Object.keys(S.channels), j.channel)}</select></label>${[
        ['company', '公司'],
        ['title', '岗位'],
        ['city', '城市'],
        ['url', '原文或申请入口'],
        ['email', '招聘邮箱'],
        ['subject_rule', '标题格式'],
        ['external_id', '职位 ID'],
        ['contact', '招聘人'],
        ['team', '团队'],
      ]
        .map(([k, l]) => input(k, l, j[k]))
        .join('')}</div>岗位正文` +
      area('jd', activeInbox.content, 9) +
      btn('add', '生成分析与草稿', '', 'primary'),
  )
}
function view(id) {
  current = app(id)
  let a = current,
    j = a.payload,
    m = a.material,
    r = a.analysis
  let editable = ['待审批', '暂缓', '已批准', '操作失败'].includes(a.status)
  let other = S.apps.filter((b) => b.job === a.job && b.id !== a.id)
  const chat = m.action === '打招呼'
  const plan = chat && r.greeting
  let preview = `<h2>${h(a.title)}</h2>${muted(a.company + ' · ' + a.city + ' · ' + j.channel + ' · ' + a.profile)}
 <div class="tools">${tag(a.status)}${tag(j.verify ? '需核实投递方式' : m.action)}${link(j.url, '打开来源')}${j.url ? tag(atsVendorOf(j.url)) : ''}${h(j.email || j.contact)}</div>
 ${jobLabels(j)} ${j.mode ? tag(j.mode) + muted(j.conditions) : ''}
 ${a.target ? btn('inquireJob', '联系招聘方', a.id, 'compact') : ''}
 ${other.map((b) => btn('view', b.payload.channel + ' #' + b.id, b.id)).join('')}
 ${reason(a) ? '<div class="warn">' + h(reason(a)) + '</div>' : ''}
 ${Object.entries(a.prior_mail || {})
   .map(
     ([address, ids]) =>
       '<div class="warn">向 ' +
       h(address) +
       ' 发过 ' +
       ids.length +
       ' 封邮件，请确认是否为同岗。 ' +
       btn('lookup', '查看已发送', address) +
       '</div>',
   )
   .join('')}
 <h3>岗位职责与条件</h3><pre>${h(j.jd)}</pre>
 ${r.match?.track ? box(r.match.track + (r.match.priority ? ' · 目标公司' : ''), muted('建议简历 · ' + (r.resume || '待补充')) + r.match.evidence.map((e) => row(h(e.skill), muted('岗位「' + e.jd + '」 → 简历「' + e.resume + '」 · ' + e.context))).join('') + muted('命中关键词 · ' + (r.match.keywords.join('、') || '无')) + muted('简历未找到依据 · ' + (r.match.missing.join('、') || '无'))) : ''}
 <details><summary>来源记录</summary><pre>${pretty(j)}</pre></details>
 <b class="grade">${r.grade} · ${r.score}</b>　${h(r.reasons.join(' / '))}
 ${muted((r.match?.track ? '方向 / 简历 / 关键词 / 公司 / 条件 / 成长　' : '方向 / 经历 / 成长 / 团队 / 条件 / 国际化　') + r.parts.join(' / ') + (r.match?.review || j.blocked ? ' · 已限制推荐分' : ''))}
 <div class="tools">${Object.entries(r.checks)
   .filter(([k, v]) => v !== '待确认')
   .map(([k, v]) => tag(k + ' · ' + v))
   .join('')}</div>
 <details><summary>待确认条件与面试准备</summary>${muted(
   Object.keys(r.checks)
     .filter((k) => r.checks[k] === '待确认')
     .join('、') || '暂无缺失项',
 )}${h(r.question)}<p>${h(r.stories.join(''))}</p></details>
 ${[...r.risks, ...r.gaps.map((g) => '未确认经验 · ' + g)].map((t) => '<div class="warn">' + h(t) + '</div>').join('')}
 ${j.email ? btn('lookup', '查询历史邮件', j.email) : ''}
 <div class="tools">${btn('preview', '本地演练 · 不发送')}${!j.blocked && ['实习僧', '企业官网', 'BOSS直聘', '小红书'].includes(j.channel) && j.url ? btn('inspect', '用 ego 核对入口') : ''}</div><div id="rehearsal"></div>
 <hr><h3>${j.verify ? '待核实 · 备用草稿' : h(m.action) + ' · 申请材料'}</h3>
 ${plan ? '<details><summary>选材依据 · ' + h(plan.hits.join('、') || '个人简介') + '</summary>' + muted('简历依据 · ' + plan.source) + muted(plan.proof.join('、') || '没有匹配项目，请手动核对') + '</details>' : muted('推荐 ' + (r.resume || '缺少匹配版本'))}
 ${m.subject ? input('subject', '邮件标题', m.subject) : ''}
 <label>正文（<span id="bodyCount">${m.body.length}</span> 字）${area('body', m.body, 8)}</label>
 ${editable && chat ? btn('rewrite', '精简版', 'short') + btn('rewrite', '按最新简历重写', 'body') + btn('copyBody', '复制正文') + '<div id="alternative"></div>' : ''}
 ${
   chat || m.action === '询问投递方式'
     ? muted('此步骤只含文字，简历须另行确认。')
     : ` <label>本次附件<select id="attachment" ${['打招呼', '询问投递方式'].includes(m.action) ? 'disabled' : ''}>${options(['', ...S.resumes.map((x) => x.file)], m.attachment)}</select></label>
 <div id="preview">${m.attachment ? link('/resume/' + encodeURIComponent(m.attachment), '预览 PDF') : muted('本次不附简历')}</div>
 <details ${m.form.length ? 'open' : ''}><summary>网申映射与进度</summary>${muted('每行填写一个标签，或输入字段 JSON 数组。敏感字段须本人在站点确认。')}${area('fields', '', 3)}${btn('map', '生成字段建议')}${area('form', JSON.stringify(m.form, null, 2), 7)}</details>`
 }
 <div id="saveHint" role="status"></div>`
  if (r.possible_duplicates?.length && editable) {
    preview +=
      '<h3>判断是否同岗</h3>' +
      r.possible_duplicates
        .map((id) => {
          const candidate = S.apps.find((b) => b.job === id)
          return candidate
            ? row(
                h(candidate.company + ' · ' + candidate.title + ' · ' + candidate.city),
                btn('view', '查看', candidate.id) + btn('resolve', '关联此岗位', id),
              )
            : ''
        })
        .join('') +
      btn('resolve', '确认是不同岗位', 0)
  }
  if (['暂缓', '已拒绝'].includes(a.status)) preview += btn('restore', '恢复到岗位池')
  if (editable)
    preview +=
      '<div class="tools">' +
      btn('edit', '保存修改') +
      btn('hold', '暂缓') +
      btn('reject', '不合适，移除') +
      (a.status === '已批准'
        ? btn('claim', '领取并进入待核验', '', 'primary')
        : j.blocked || j.closed || j.verify
          ? muted('需核实来源并补录完整岗位后再审批')
          : btn('approve', '确认本次操作', '', 'primary')) +
      '</div>' +
      muted('审批不触发发送。修改后请先保存，外部执行前必须核对账号与历史。')
  if (a.status === '待核验')
    preview +=
      '<div class="warn">禁止重复执行。核对实际结果后登记，结果不明请保持待核验。</div>' +
      input('proof', '真实消息 ID、申请编号、成功页或失败证据') +
      btn('receipt', '已核验成功') +
      btn('fail', '已确认失败')
  if (a.status.startsWith('已打招呼')) preview += btn('resume', '另行准备简历')
  preview +=
    '<hr><h3>跟进记录</h3>' +
    S.events
      .filter((e) => e.aid == id)
      .map((e) => row(tag(e.status) + ' ' + h(e.detail) + muted(when(e.at))))
      .join('') +
    `<div class="tools"><select id="kind">${options(['偏好', '招聘方回复', '已读', '补充材料', '面试邀约', '面试中', '面试反馈', '回复草稿', 'Offer', '拒绝', '岗位关闭', '放弃'])}</select><input id="date" type="datetime-local"></div>` +
    area('note', '', 3) +
    btn('note', '登记事实或反馈') +
    btn('reply', '起草回复')
  modal(preview)
  if (editable) {
    if ($('#attachment'))
      $('#attachment').onchange = () =>
        ($('#preview').innerHTML = val('attachment')
          ? link('/resume/' + encodeURIComponent(val('attachment')), '预览 PDF')
          : muted('本次不附简历'))
    const primary = $('article button[data-op="approve"],article button[data-op="claim"]')
    const original = primary?.dataset.op
    const changed = () => {
      $('#bodyCount').textContent = $('#body').value.length
      const dirty = Object.entries(materialValues()).some(
        ([k, v]) => JSON.stringify(v) !== JSON.stringify(m[k]),
      )
      $('#saveHint').textContent = dirty ? '修改尚未保存。保存后可核对全文，再单独确认。' : ''
      if (primary) {
        primary.dataset.op = dirty ? 'edit' : original
        primary.textContent = dirty
          ? '保存并继续核对'
          : original === 'approve'
            ? '确认本次操作'
            : '领取并进入待核验'
      }
    }
    for (const el of document.querySelectorAll('#body,#attachment,#subject,#form')) el.oninput = changed
  }
  if (!editable)
    for (const el of document.querySelectorAll(
      '#body,#subject,#attachment,#fields,#form,button[data-op="map"]',
    ))
      el.disabled = true
  if (j.blocked && $('button[data-op="approve"]')) $('button[data-op="approve"]').disabled = true
}
async function fileData() {
  let f = $('#file').files[0]
  if (!f) return {}
  if (f.size > 16 * 1024 * 1024) throw Error('单个文件请控制在 16 MB 内')
  return {
    name: f.name,
    file: await new Promise((resolve, reject) => {
      let r = new FileReader()
      r.onload = () => resolve(r.result.split(',')[1])
      r.onerror = reject
      r.readAsDataURL(f)
    }),
  }
}
function go(t) {
  dlg.close()
  tab = t
  render()
  window.scrollTo(0, 0)
}
function fields(names) {
  return Object.fromEntries(names.split(' ').map((k) => [k, val(k)]))
}
let batch = []
function materialValues(strict = false) {
  let form = current.material.form
  if ($('#form')) {
    try {
      form = JSON.parse(val('form'))
    } catch {
      if (strict) throw Error('请检查网申表单格式')
      form = null
    }
  }
  return {
    body: val('body'),
    subject: $('#subject') ? val('subject') : '',
    attachment: $('#attachment') ? val('attachment') : '',
    form,
  }
}
async function act(op, id) {
  if (op === 'inquire' || op === 'inquireJob') {
    const a = op === 'inquireJob' ? app(id) : null
    const c = a ? S.companies.find((x) => x.name === a.target) : S.companies[id]
    const j = a?.payload
    const key = String(a?.id || 'general')
    const draft = c.inquiries?.[key]
    const question =
      j?.question ||
      (a
        ? '这个岗位还在招吗？想了解可接受的到岗时间、办公地点及远程安排。'
        : '请问团队近期是否开放 AI 产品或用户增长方向的实习？是否接受远程协作？')
    const message = /^[A-Z]/.test(question)
      ? `Hi ${c.name} team, I’m interested in the ${a.title} role. ${question} Thank you!`
      : `您好！我是${S.candidate.name}，想了解${c.name}的${a?.title || '实习机会'}。${question}谢谢！`
    return modal(
      '<h2>联系招聘方 · ' +
        h(c.name) +
        '</h2>' +
        (a ? link(j.url, a.title) : companyLink(c)) +
        muted('只保存本地草稿。发送前须核对招聘身份和历史，并单独确认收件人和正文。') +
        input('contactTo', '公开招聘邮箱或招聘人主页', draft?.to ?? j?.email ?? '') +
        area('contactText', draft?.text ?? message) +
        btn('saveInquiry', '保存咨询草稿', S.companies.indexOf(c) + '/' + key, 'primary') +
        btn('copyInquiry', '复制正文'),
    )
  }
  if (op === 'copyInquiry') {
    await navigator.clipboard.writeText(val('contactText'))
    return toast('已复制，未发送')
  }
  if (op === 'saveInquiry') {
    const [index, key] = id.split('/')
    const value = structuredClone(S.companies),
      c = value[index]
    if (!val('contactText')) throw Error('请填写咨询正文')
    c.inquiries = { ...c.inquiries, [key]: { to: val('contactTo'), text: val('contactText') } }
    await call('save', { name: 'companies', value })
    dlg.close()
    await refresh()
    return toast('咨询草稿已保存，未发送')
  }
  if (op === 'copyBody') {
    await navigator.clipboard.writeText(val('body'))
    $('#saveHint').textContent = '正文已复制，未外发'
    return
  }
  if (op === 'rewrite') {
    const dest = $('#alternative')
    const result = await call('greeting', { id: current.id })
    const text = id === 'short' ? result.short : result.body
    if (!dest.isConnected) return
    if (text === val('body')) {
      dest.textContent = '当前已是这个版本。'
      return
    }
    dest.innerHTML =
      muted(result.hits.join('、') + ' · ' + result.source) +
      '<p>' +
      h(text) +
      '</p>' +
      btn('useDraft', '替换到编辑框')
    dest.dataset.text = text
    return
  }
  if (op === 'useDraft') {
    const dest = $('#alternative'),
      old = $('#body').value
    $('#body').value = dest.dataset.text
    dest.dataset.text = old
    dest.innerHTML = '<p>' + h(old) + '</p>' + btn('useDraft', '换回上一版')
    $('#body').dispatchEvent(new Event('input'))
    return
  }
  if (op === 'setup') {
    await call(
      'setup',
      fields('name email school degree major graduation start days months skills intro summary'),
    )
    tab = '总览'
    await refresh()
    return act('upload')
  }
  if (op === 'sourcePhoto') {
    const a = current
    go('收件箱')
    $('#text').value = [
      '公司：' + a.company,
      '岗位：' + a.title,
      '城市：' + (a.city || ''),
      a.payload.url,
    ].join('\n')
    $('#file').click()
    return
  }
  if (op === 'continueCheck') return act('inspect', 'resume')
  if (op === 'mailGuide') {
    return modal(
      '<h2>更新求职邮件</h2>' +
        muted('本地工作台不会自动读取邮箱。请在连接 Gmail 的 Codex 会话中发送以下请求。') +
        area(
          'mailPrompt',
          '请核对 Gmail 当前账号，分批读取最近 60 天已发送邮件，结合主题、正文和附件识别求职邮件，提取岗位名称，单独标记回复。按消息 ID 增量同步到 Career Desk，核对数量，不发送任何邮件。',
          5,
        ) +
        btn('copyMail', '复制同步请求'),
    )
  }
  if (op === 'copyMail') {
    await navigator.clipboard.writeText(val('mailPrompt'))
    dlg.close()
    toast('已复制同步请求')
    return
  }
  if (op === 'unverified' || op === 'explore') {
    go('岗位池')
    $('#stage').value = op === 'explore' ? '值得深挖' : '待核实'
    $('#stage').oninput()
    return
  }
  if (op === 'dismiss') {
    const a = app(id)
    await call('reject', { id: a.id, updated: a.updated })
    await refresh()
    toast('已移除，可在岗位池恢复')
    return
  }
  if (op === 'intent') {
    const c = S.settings.profiles[S.settings.active],
      x = c.intent
    if (!x) throw Error('当前配置未启用定向匹配')
    return modal(
      '<h2>求职意向</h2>' +
        ['AI 产品与运营', '硬件与具身产品', 'AIGC 产品']
          .map(
            (t) =>
              '<label><input type="checkbox" name="track" value="' +
              t +
              '" ' +
              (x.tracks.includes(t) ? 'checked' : '') +
              '>' +
              t +
              '</label>',
          )
          .join('') +
        input('kw', '关键词（逗号分隔）', c.keywords.join('，')) +
        input('co', '优先公司', x.companies.join('，')) +
        input('ex', '排除的职位词', x.exclude.join('，')) +
        btn('saveIntent', '保存并重新匹配'),
    )
  }
  if (op === 'saveIntent') {
    const v = structuredClone(S.settings),
      c = v.profiles[v.active],
      split = (id) =>
        val(id)
          .split(/[,，、]/)
          .map((t) => t.trim())
          .filter(Boolean)
    c.intent = {
      tracks: [...document.querySelectorAll('[name=track]:checked')].map((e) => e.value),
      companies: split('co'),
      exclude: split('ex'),
    }
    if (!c.intent.tracks.length) throw Error('请至少选择一个方向')
    c.keywords = split('kw')
    await call('save', { name: 'settings', value: v })
    dlg.close()
    await refresh()
    return
  }
  if (op === 'doctor') {
    const node = $('#ego-state')
    node.textContent = '检查中…'
    node.textContent = await call(op)
    return
  }
  if (op === 'preview' || op === 'inspect') {
    const a = current
    if (
      Object.entries(materialValues(true)).some(
        ([k, v]) => JSON.stringify(v) !== JSON.stringify(a.material[k]),
      )
    )
      throw Error('请先保存材料再演练')
    const container = $('#rehearsal')
    container.textContent = op === 'inspect' ? '正在读取职位页，不填表、不点击…' : '正在校验材料…'
    let report
    try {
      report = await call(op, { id: a.id, updated: a.updated, resume_login: id === 'resume' })
    } catch (e) {
      container.innerHTML =
        '<div class="warn" role="status">' +
        h(e.message) +
        '</div>' +
        btn('preview', '只检查本地材料') +
        link(a.payload.url, '查看原始来源') +
        (a.payload.channel === '小红书' ? btn('sourcePhoto', '补充岗位截图') : '')
      return
    }
    if (report.manual) {
      container.innerHTML = box(
        report.channel + ' · 等待你完成登录',
        muted('已切换到 ego lite。请在原窗口完成登录或验证，再点击下方按钮。本人操作完成前不会继续。') +
          (report.channel === '小红书'
            ? muted('小红书可能打开 rednote。若原帖失效，可以回到收件箱补充岗位截图。')
            : '') +
          btn('continueCheck', '我已登录，继续核对', '', 'primary') +
          btn('preview', '先看本地材料'),
      )
      container.scrollIntoView({ block: 'nearest' })
      return
    }
    if (report.updated !== a.updated) throw Error('材料已改变，请刷新')
    container.innerHTML = box(
      op === 'inspect' ? '只读网页检查，未外发' : '仅检查已保存材料，未外发',
      report.checks.map((v) => muted('✓ ' + v)).join('') +
        report.todo.map((v) => '<p class="warn">' + h(v) + '</p>').join('') +
        (report.form.length
          ? '<details><summary>本地字段建议</summary><pre>' + pretty(report.form) + '</pre></details>'
          : ''),
    )
    return
  }
  if (op === 'view') return view(id)
  if (op === 'parse') return parse(id)
  if (op === 'history' || op === 'lookup') {
    query = id
    return go('投递记录')
  }
  if (op === 'inbox') {
    const idx = await call(op, { text: val('text'), ...(await fileData()) })
    await refresh()
    return parse(idx)
  }
  if (op === 'add') {
    if (val('jd').replace(/https?:\/\/\S+/g, '').length < 15) throw Error('正文不足，请补读 JD')
    const aid = await call('add', {
      inbox: activeInbox.id,
      job: fields('company title channel city email url subject_rule external_id team contact jd'),
    })
    await refresh()
    return view(aid)
  }
  if (op === 'scan' || op === 'platformScan') {
    modal(
      '<h2>' +
        h(id) +
        ' · 更新在招岗位</h2>' +
        muted('自动翻阅支持的公开列表，再核对职位正文。关闭窗口会停止读取下一条详情。') +
        '<p id="scanStatus" role="status">正在读取招聘列表…</p><div id="results"></div>',
    )
    const progress = $('#scanStatus'),
      results = $('#results')
    const { urls, fresh, listed, pages, stop, total } = await call('openings', {
      company: id,
      platform: op === 'platformScan',
    })
    const status = {
      end: '已到末页',
      single: '仅核对可见列表',
      limit: '本次达到页数上限',
      empty: '未读取到可识别的岗位卡片',
      timeout: '读取超时，保留已读结果',
      partial: '部分卡片无法识别',
      repeat: '遇到重复页面，已停止',
    }[stop]
    const summary = `已读 ${pages} 页 · 读取 ${total} 张职位卡片 · 方向初筛 ${listed} 个 · 新链接 ${fresh} 个 · ${status}`
    if (!progress.isConnected || !dlg.open) return
    if (!urls.length) {
      progress.textContent = summary
      return
    }
    let done = 0,
      added = 0,
      failed = 0
    for (const url of urls) {
      if (!progress.isConnected || !dlg.open) break
      progress.textContent = summary + '，正在核对 ' + (done + 1) + ' / ' + urls.length
      try {
        const msg = await call('capture', { company: id, url })
        if (msg.startsWith('已收录')) added++
        results.insertAdjacentHTML('beforeend', row(h(msg), link(url, '原文')))
        done++
      } catch (e) {
        if (/登录|验证|控制权|手动|安全|本人|超时|时限/.test(e.message)) {
          progress.textContent = summary + '。已核对 ' + done + ' 条。' + e.message
          await refresh()
          return
        }
        results.insertAdjacentHTML('beforeend', row(h(e.message), link(url, '待核对')))
        failed++
        done++
      }
    }
    progress.textContent =
      summary + `。检查 ${done} 条，新增 ${added} 条，未完成 ${failed} 条。未对外发送。`
    await refresh()
    return
  }
  if (op === 'capture')
    return modal(
      '<h2>' +
        h(id) +
        ' · 读取职位</h2>' +
        muted('粘贴实习僧或支持的官网职位详情链接。ego 只读正文与申请状态，按档案筛选并查重。') +
        input('jobUrl', '职位链接') +
        btn('captureNow', '读取并匹配', id, 'primary') +
        '<p id="progress" role="status"></p>',
    )
  if (op === 'captureNow') {
    const progress = $('#progress')
    progress.textContent = '正在读取职位详情…'
    try {
      const result = await call('capture', { company: id, url: val('jobUrl') })
      await refresh()
      progress.textContent = result
    } catch (e) {
      progress.textContent = e.message
    }
    return
  }
  if (op === 'company') {
    const c = S.companies[id] || {}
    return modal(
      '<h2>' +
        (c.name ? '编辑公司' : '添加公司') +
        '</h2>' +
        input('companyName', '公司名称', c.name) +
        input('companyURL', '招聘网址', c.url) +
        `<label>列表类型<select id="layout">${Object.entries({
          '': '自动识别飞书招聘，其他网址仅收藏',
          ats: '通用职位列表 /position/编号/detail',
          campus: '校园招聘 /campus/position/编号',
          post: '职位列表 post_detail.html',
          union: '校园招聘 /web/position/detail',
          positions: '详情核对 /campus/positions/编号',
        })
          .map(([k, v]) => `<option value="${k}" ${c.layout === k ? 'selected' : ''}>${v}</option>`)
          .join('')}</select></label>` +
        input('entry', '入口名称', c.entry || '招聘入口') +
        input('aliases', '业务线或别名，用逗号分隔', (c.aliases || []).join('，')) +
        input('priority', '优先级（1 最高）', c.priority || 1) +
        input('companySector', '方向', c.sector) +
        input('note', '备注', c.note) +
        btn('saveCompany', '保存', id, 'primary') +
        (c.name ? btn('unfollow', '取消关注', id) : ''),
    )
  }
  if (op === 'unfollow') {
    const c = S.companies[id]
    if (!c || !confirm('从本机清单移除「' + c.name + '」？已收录的岗位和投递记录将保留。')) return
    await call('save', { name: 'companies', value: S.companies.filter((x) => x !== c) })
    dlg.close()
    return refresh()
  }
  if (op === 'saveCompany') {
    const name = val('companyName'),
      url = val('companyURL'),
      priority = Number(val('priority'))
    if (!name || !Number.isSafeInteger(priority) || priority < 1)
      throw Error('请填写公司名称和正整数优先级')
    if (url && !/^https?:\/\//i.test(url)) throw Error('请填写完整的 http 或 https 链接')
    if (url) {
      const u = new URL(url)
      if (
        u.username ||
        u.password ||
        /token|secret|session|auth|cookie|password/i.test(u.search + u.hash)
      )
        throw Error('请移除登录凭据后再保存')
    }
    const value = S.companies.slice()
    if (value.some((c, i) => String(i) !== id && c.name.toLowerCase() === name.toLowerCase()))
      throw Error('公司已存在，请直接编辑')
    value[id === '' ? value.length : Number(id)] = {
      ...value[id],
      name,
      url,
      entry_checked: url === value[id]?.url ? value[id]?.entry_checked : undefined,
      priority,
      layout: val('layout'),
      entry: val('entry'),
      note: val('note'),
      sector: val('companySector'),
      unverified: url === value[id]?.url ? value[id]?.unverified : '',
      aliases: val('aliases')
        .split(/[,，、]/)
        .map((x) => x.trim())
        .filter(Boolean),
    }
    await call('save', { name: 'companies', value })
    dlg.close()
    return refresh()
  }
  if (op === 'config')
    return modal(
      '<h2>编辑本地数据</h2>' +
        muted('保存前请核对 JSON。已批准的材料受配置校验保护。') +
        area(
          'json',
          JSON.stringify(id === 'resumes' ? S.resumes.map(({ content, ...r }) => r) : S[id], null, 2),
          22,
        ) +
        btn('save', '保存', id, 'primary'),
    )
  if (op === 'upload')
    return modal(
      '<h2>注册简历</h2><input type="file" id="file" accept=".pdf">' +
        input('version', '版本') +
        input('market', '市场', 'CN') +
        input('lang', '语言', 'zh') +
        input('tags', '技能标签，空格分开') +
        btn('register', '注册'),
    )
  if (op === 'save') await call(op, { name: id, value: JSON.parse(val('json')) })
  else if (op === 'register')
    await call(op, { ...(await fileData()), ...fields('version market lang tags') })
  else if (op === 'backup')
    return modal('<h2>已创建并校验文件摘要</h2><pre>' + h(await call(op)) + '</pre>')
  else if (op === 'del' || op === 'forget') {
    if (!confirm('确定删除这条本地记录？')) return
    await call('delete', { table: op === 'del' ? 'inbox' : 'feedback', id })
  } else if (op === 'batch') {
    batch = [...document.querySelectorAll('[name=batch]:checked')].map((b) => app(b.value))
    if (!batch.length) throw Error('请先勾选岗位')
    return modal(
      '<h2>仅授权以下 ' +
        batch.length +
        ' 项</h2>' +
        batch
          .map((a) =>
            box(
              a.company + ' · ' + a.title,
              '<pre>' + pretty({ 来源: a.payload, 分析: a.analysis, 操作: a.material }) + '</pre>',
            ),
          )
          .join('') +
        btn('confirmBatch', '逐项核对无误，批准本批', '', 'primary'),
    )
  } else if (op === 'confirmBatch') {
    await call('batch', { confirmed: true, items: batch.map(({ id, updated }) => ({ id, updated })) })
  } else {
    const a = current,
      m = a.material,
      params = { id: a.id, updated: a.updated }
    if (op === 'resolve') {
      if (!confirm('确认这个来源的归属？请先保存其他改动。')) return
      params.target = Number(id)
    }
    if (op === 'map') {
      const t = val('fields')
      $('#form').value = JSON.stringify(
        await call(op, {
          fields: t.startsWith('[') ? JSON.parse(t) : t.split('\n').filter(Boolean),
          resume: val('attachment'),
        }),
        null,
        2,
      )
      $('#form').dispatchEvent(new Event('input'))
      return
    }
    if (op === 'reply') {
      const t = val('note')
      $('#kind').value = '回复草稿'
      $('#note').value = /面试|时间/.test(t)
        ? '您好，感谢面试邀请！方便告知面试形式、预计时长和可选时段吗？我核对日程后尽快回复。'
        : /作品|项目|经历/.test(t)
          ? '您好，感谢关注！' + a.analysis.stories[0] + '请问您更希望了解具体过程还是项目成果？'
          : '您好，感谢您的回复！方便说明希望我补充的具体信息和提交方式吗？'
      return
    }
    if (['edit', 'approve', 'claim'].includes(op)) {
      const edit = materialValues(true)
      if (op === 'edit') Object.assign(params, edit)
      else if (Object.keys(edit).some((k) => JSON.stringify(edit[k]) !== JSON.stringify(m[k])))
        throw Error('材料有变动，请先保存并重新审批')
    }
    if (op === 'approve') {
      if (!confirm('已核对岗位、完整内容、附件、来源与风险，仅授权本次' + m.action + '？')) return
      params.confirmed = true
    }
    if (op === 'claim') {
      params.preflight = prompt(
        '先核对实际账号、入口与历史，再填写核验依据。领取后将锁定，需在外部单独执行。',
      )
      if (!params.preflight) return
    }
    if (op === 'receipt' || op === 'fail') {
      if (!confirm('已在对应平台核实真实结果和凭证？')) return
      Object.assign(params, { proof: val('proof'), verified: true, failed: op === 'fail' })
      op = 'receipt'
    }
    if (op === 'note') Object.assign(params, { kind: val('kind'), text: val('note'), date: val('date') })
    await call(op, params)
    await refresh()
    if (['approve', 'reject', 'hold', 'restore'].includes(op)) {
      dlg.close()
      toast('已更新，未外发')
      return
    }
    view(a.id)
    if (op === 'edit') {
      $('#saveHint').textContent = '修改已保存，尚未确认。请核对正文。'
      $('#body').scrollIntoView({ block: 'center' })
    }
    return
  }
  dlg.close()
  await refresh()
  toast('已保存')
}
$('#close').onclick = () => dlg.close()
document.addEventListener('click', async (e) => {
  const b = e.target.closest('button')
  if (!b) return
  if (b.dataset.tab) return go(b.dataset.tab)
  if (!b.dataset.op) return
  b.disabled = true
  try {
    await act(b.dataset.op, b.dataset.id)
  } catch (error) {
    if (dlg.open) {
      let warning = $('#modal-error')
      if (!warning) {
        warning = document.createElement('div')
        warning.id = 'modal-error'
        warning.className = 'warn'
        warning.setAttribute('role', 'alert')
        $('article').prepend(warning)
      }
      warning.textContent = error.message
      warning.scrollIntoView({ block: 'nearest' })
    } else toast(error.message)
  } finally {
    b.disabled = false
  }
})
async function start() {
  const query = new URLSearchParams(location.search)
  if (query.get('page') === 'companies') tab = '目标公司'
  await refresh()
  if (['winter', 'remote'].includes(query.get('page')) && S.candidate.name) {
    go('岗位池')
    $('#stage').value = query.get('page') === 'winter' ? '寒假实习' : '跨境远程'
    $('#stage').oninput()
  }
  if (query.get('page') === 'explore' && S.candidate.name) await act('explore', '')
  if ($('#sector') && query.get('focus') === 'global') {
    $('#sector').value = '跨境 AI'
    $('#sector').onchange()
  }
  if ($('#companySearch') && query.has('company')) {
    $('#companySearch').value = query.get('company')
    $('#companySearch').oninput()
  }
  const id = query.get('job')
  if (!id || !S.candidate.name || !app(id)) return
  view(id)
  if (query.get('section') === 'draft') {
    const focus = $('#body')
    if (focus) focus.scrollIntoView({ block: 'center' })
  }
}
start().catch((e) => toast(e.message))

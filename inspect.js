// ego-browser nodejs, public job page only. Never read input values.
const name = TASK_NAME
const entry = (await listTaskSpaces()).find((s) => s.name === name)
if (
  entry &&
  entry.ownership !== 'agent' &&
  !(entry.ownership === 'agentDelegatedToUser' && RESUME_LOGIN)
) {
  console.log('CAREER_PAGE:{"manual":true}')
} else {
  const task = !entry
    ? await createTaskSpace(name)
    : entry.ownership === 'agentDelegatedToUser'
      ? await takeOverTaskSpace(name)
      : await useTaskSpace(name)
  const page = task.page('p1')
  try {
    const target = new URL(JOB_URL)
    const stillHere =
      entry &&
      (await page.evaluate(
        ({ origin, path, fragment }) =>
          (location.origin === origin ||
            (origin === 'https://www.xiaohongshu.com' &&
              location.origin === 'https://www.rednote.com')) &&
          location.pathname === path &&
          location.hash === fragment,
        { origin: target.origin, path: target.pathname, fragment: target.hash },
      ))
    // A partial public job page can retain its title after the detail request failed.
    const incomplete =
      stillHere &&
      target.hostname.endsWith('.jobs.feishu.cn') &&
      (await page.evaluate(() => /职位描述\s*--/.test(document.body?.innerText || '')))
    if (!stillHere || incomplete) {
      const sameDocument =
        target.hash && (await page.evaluate((origin) => location.origin === origin, target.origin))
      await page.goto(JOB_URL, { timeout: 24000 })
      if (sameDocument) await page.reload({ timeout: 24000 })
    }
  } catch (error) {
    // A slow subresource can delay load even when the job is already visible.
    if (!/timeout|timed out/i.test(error.message) || /EGO_USER_TAKEOVER/.test(error.message)) throw error
  }
  await page.waitForFunction(() => !!document.body?.innerText.trim(), undefined, { timeout: 8000 })
  if (
    await page.evaluate(() => ['www.xiaohongshu.com', 'www.rednote.com'].includes(location.hostname))
  ) {
    try {
      await page.waitForFunction(
        () =>
          !!document.querySelector('#detail-desc, .note-content .desc, .login-container') ||
          /扫码登录|登录后查看|安全验证|笔记不存在|无法查看/.test(document.body.innerText),
        undefined,
        { timeout: 6000 },
      )
    } catch (error) {
      if (!/timeout|timed out/i.test(error.message) || /EGO_USER_TAKEOVER/.test(error.message))
        throw error
    }
  }
  if (!['www.xiaohongshu.com', 'www.rednote.com', 'www.zhipin.com'].includes(new URL(JOB_URL).hostname))
    await page.waitForFunction(
      () =>
        /无法投递|已下线|公司简介|Apply for this Job|Job not found|投递简历|立即申请|\n投递(?:\n|$)|\nApply(?:\n|$)|安全验证|请先登录/.test(
          document.body?.innerText || '',
        ),
      undefined,
      { timeout: 26000 },
    )
  const result = await page.evaluate(() => {
    const visible = (el) => !!el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden'
    const xhs = ['www.xiaohongshu.com', 'www.rednote.com'].includes(location.hostname)
    const text = document.body.innerText
    const requested = new URL(JOB_URL)
    if (
      (requested.search && location.search !== requested.search) ||
      (requested.hash && location.hash !== requested.hash)
    )
      return { origin: location.origin, path: '' }
    if (
      xhs &&
      (location.pathname === '/404' ||
        /当前笔记暂时无法浏览|请打开小红书扫码查看|笔记不存在/.test(text)) &&
      !/安全验证|请完成验证/.test(text)
    )
      return { unavailable: true, origin: location.origin }
    const note = xhs && document.querySelector('#detail-desc, .note-content .desc')
    if (
      (xhs &&
        !(note && visible(note) && note.innerText.trim()) &&
        ([...document.querySelectorAll('.login-container,.side-bar .login-btn')].some(visible) ||
          /扫码登录|登录后查看|登录后浏览|Log in to view/i.test(text))) ||
      /(?:^|\n)安全验证(?:$|[，。！\n])|请完成验证|滑动验证|verify you are human|请先登录|登录查看完整内容/i.test(
        text,
      ) ||
      /\/(passport|login|security)(\/|\.|$)/i.test(location.pathname)
    )
      return { manual: true }
    if (xhs) {
      // Exclude suggested posts and comments, which may contain unrelated addresses.
      return {
        origin: location.origin,
        path: location.pathname,
        title: document.title,
        text: note && visible(note) ? note.innerText.slice(0, 12000) : '',
        fields: [],
      }
    }
    const fields = [...document.querySelectorAll('input,select,textarea')]
      .filter(visible)
      .slice(0, 100)
      .map((el) => {
        const upload = el.type === 'file' && el.closest('.file-upload')?.innerText.split('\n')[0]
        const label = (
          upload ||
          el.labels?.[0]?.innerText ||
          el.getAttribute('aria-label') ||
          el.placeholder ||
          ''
        )
          .trim()
          .slice(0, 180)
        return {
          label,
          type: el.type,
          required: el.required || el.getAttribute('aria-required') === 'true' || /[*＊]$/.test(label),
        }
      })
      .filter((f) => f.label)
    return {
      origin: location.origin,
      path: location.pathname,
      title: document.title,
      text: text.slice(0, 20000),
      fields,
    }
  })
  console.log('CAREER_PAGE:' + JSON.stringify(result))
  if (result.manual) await task.handOff()
}

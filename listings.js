// Reads only visible listing cards. Never click a job or an application action.
async function collectListings(page, origin, maxPages) {
  const seen = new Set(),
    cards = new Map()
  let stop = 'limit',
    pages = 0
  const next = 'li.atsx-pagination-next a,li.ant-pagination-next button'
  const path =
    '/(?:intern/inn_|position/\\d+|positions/\\d+|post_detail|position/detail|[\\w-]+/[a-f0-9-]{36}|careers/roles/)'
  const blocked =
    '(?:^|[。\\n])安全验证(?:$|[，。！\\n])|请完成验证|请先登录|验证码登录|滑动验证|verify you are human'
  while (pages < maxPages) {
    const state = await page.evaluate(
      ({ origin, next, path, blocked }) => {
        if (location.origin !== origin || new RegExp(blocked, 'i').test(document.body?.innerText || ''))
          return { manual: true }
        const route = new RegExp(path)
        const jobs = [...document.links]
          .filter((a) => a.origin === origin && a.getClientRects().length && route.test(a.pathname))
          .map((a) => {
            const url =
              a.origin +
              a.pathname +
              (/^(?:\?postid=\d+|\?highlightType=campus&jobUnionId=\d+)$/.test(a.search) ? a.search : '')
            return [
              url,
              a.innerText.trim().split('\n')[0].slice(0, 140),
              a.innerText.trim().slice(0, 180),
            ]
          })
        const control = document.querySelector(next)
        const button = control?.closest?.('li') || control
        const active = Number(
          document
            .querySelector('li.atsx-pagination-item-active,li.ant-pagination-item-active')
            ?.getAttribute('title'),
        )
        const number =
          active > 0
            ? 'li.atsx-pagination-item[title="' +
              (active + 1) +
              '"] a,li.ant-pagination-item[title="' +
              (active + 1) +
              '"] a'
            : ''
        return {
          jobs,
          selector: number && document.querySelector(number)?.getClientRects().length ? number : next,
          more: !!button?.getClientRects().length && button.getAttribute('aria-disabled') === 'false',
          pager: !!button && button.getAttribute('aria-disabled') === 'true',
        }
      },
      { origin, next, path, blocked },
    )
    if (state.manual) return { manual: true, pages }
    if (!state.jobs.length) {
      stop = 'empty'
      break
    }
    const key = state.jobs
      .map((row) => row[0])
      .sort()
      .join('|')
    if (seen.has(key)) {
      stop = 'repeat'
      break
    }
    seen.add(key)
    pages++
    for (const row of state.jobs) cards.set(row[0], row)
    if (!state.more) {
      stop = state.pager ? 'end' : 'single'
      break
    }
    if (pages === maxPages) break
    try {
      await page.click(state.selector)
      await page.waitForFunction(
        ({ key, path, origin, blocked }) => {
          if (
            location.origin !== origin ||
            new RegExp(blocked, 'i').test(document.body?.innerText || '')
          )
            return true
          const route = new RegExp(path)
          const urls = [...document.links]
            .filter((a) => a.origin === origin && a.getClientRects().length && route.test(a.pathname))
            .map(
              (a) =>
                a.origin +
                a.pathname +
                (/^(?:\?postid=\d+|\?highlightType=campus&jobUnionId=\d+)$/.test(a.search)
                  ? a.search
                  : ''),
            )
          return urls.length > 0 && urls.sort().join('|') !== key
        },
        { key, path, origin, blocked },
        { timeout: 20000 },
      )
    } catch (e) {
      if (!/timeout|timed out/i.test(e.message)) throw e
      stop = 'timeout'
      break
    }
  }
  return {
    pages,
    stop,
    total: cards.size,
    rows: [...cards.values()].filter(
      ([, title]) =>
        /产品|运营|增长|社区|创作者|交互|用户研究|用户调研|寒假|冬季|AIGC|product|growth|community|marketing|creator/i.test(
          title,
        ) && !/工程师|开发实习|研发实习|算法实习|视觉设计师|销售经理|产品设计师/i.test(title),
    ),
  }
}

// Some campus lists open a separate detail tab and have no anchors.
// Only a job title inside a visible internship card can be clicked.
async function collectCampusCards(page, task, origin, maxPages) {
  const card = 'div[class^="item___"]'
  const seen = new Set(),
    rows = new Map()
  let pages = 0,
    stop = 'limit',
    total = 0
  while (pages < maxPages) {
    const state = await page.evaluate(
      ({ card, origin }) => {
        const text = document.body.innerText
        if (
          location.origin !== origin ||
          /请先登录|请完成验证|滑动验证|(?:^|\n)安全验证(?:\n|$)/.test(text)
        )
          return { manual: true }
        const next = document.querySelector('li.ant-pagination-next')
        const jobs = [...document.querySelectorAll(card)]
          .filter(
            (e) =>
              e.getClientRects().length &&
              e.innerText.includes('工作地点') &&
              e.innerText.includes('所属业务'),
          )
          .map((e) => [e.firstElementChild?.innerText.trim() || '', e.innerText.slice(0, 180)])
        return { jobs, next: next?.getAttribute('aria-disabled') }
      },
      { card, origin },
    )
    if (state.manual) return { manual: true, pages }
    if (!state.jobs.length) {
      stop = 'empty'
      break
    }
    const key = JSON.stringify(state.jobs)
    if (seen.has(key)) {
      stop = 'repeat'
      break
    }
    seen.add(key)
    pages++
    total += state.jobs.length
    try {
      for (const [title, summary] of state.jobs) {
        if (
          !/产品|运营|增长|交互|用户研究/.test(title) ||
          /工程师|申请|投递|提交|发送|登录|联系|开发|销售/.test(title) ||
          !/^[-一-龥A-Za-z0-9 （）()·/]{2,52}$/.test(title)
        )
          continue
        const receipt = await page.click(card + ' > div:first-child > span:text-is("' + title + '")')
        if (receipt.popups.length !== 1)
          return { pages, total, stop: 'partial', rows: [...rows.values()] }
        const detail = task.page(receipt.popups[0].label)
        try {
          await detail.waitForFunction(
            (origin) => location.origin === origin && /^#\/details\?id=\d+$/.test(location.hash),
            origin,
            { timeout: 15000 },
          )
          const link = await detail.url()
          rows.set(link, [link, title, summary])
        } finally {
          await detail.close()
        }
      }
      if (state.next !== 'false') {
        stop = state.next === 'true' ? 'end' : 'single'
        break
      }
      if (pages === maxPages) break
      await page.click('li.ant-pagination-next a')
      await page.waitForFunction(
        ({ card, key }) => {
          const items = [...document.querySelectorAll(card)]
            .filter(
              (e) =>
                e.getClientRects().length &&
                e.innerText.includes('工作地点') &&
                e.innerText.includes('所属业务'),
            )
            .map((e) => [e.firstElementChild?.innerText.trim() || '', e.innerText.slice(0, 180)])
          return items.length > 0 && JSON.stringify(items) !== key
        },
        { card, key },
        { timeout: 20000 },
      )
    } catch (e) {
      if (!/timeout|timed out/i.test(e.message)) throw e
      stop = 'timeout'
      break
    }
  }
  return { pages, total, stop, rows: [...rows.values()] }
}

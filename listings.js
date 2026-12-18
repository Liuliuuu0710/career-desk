// Reads only visible listing cards. Never click a job or an application action.
async function collectListings(page, origin, maxPages) {
  const seen = new Set(), cards = new Map()
  let stop = 'limit', pages = 0
  const next = 'li.atsx-pagination-next,li.ant-pagination-next button'
  const path = '/(?:intern/inn_|position/\\d+|positions/\\d+|post_detail|position/detail|[\\w-]+/[a-f0-9-]{36}|careers/roles/)'
  const blocked = '安全验证|请完成验证|请先登录|验证码登录|滑动验证|verify you are human'
  while (pages < maxPages) {
    const state = await page.evaluate(({origin,next,path,blocked})=>{
      if(location.origin!==origin || new RegExp(blocked,'i').test(document.body?.innerText||''))return {manual:true}
      const route=new RegExp(path)
      const jobs=[...document.links].filter(a=>a.origin===origin && a.getClientRects().length && route.test(a.pathname)).map(a=>{
        const url=a.origin+a.pathname+(/^(?:\?postid=\d+|\?highlightType=campus&jobUnionId=\d+)$/.test(a.search)?a.search:'')
        return [url,a.innerText.trim().split('\n')[0].slice(0,140),a.innerText.trim().slice(0,180)]
      })
      const control=document.querySelector(next)
      const button=control?.closest?.("li")||control
      return {jobs,more:!!button?.getClientRects().length && button.getAttribute('aria-disabled')==='false',pager:!!button}
    },{origin,next,path,blocked})
    if(state.manual)return {manual:true,pages}
    if(!state.jobs.length){stop='empty';break}
    const key=state.jobs.map(row=>row[0]).sort().join('|')
    if(seen.has(key)){stop='repeat';break}
    seen.add(key)
    pages++
    for(const row of state.jobs)cards.set(row[0],row)
    if(!state.more){stop=state.pager?'end':'single';break}
    if(pages===maxPages)break
    try{
      await page.click(next)
      await page.waitForFunction(({key,path,origin,blocked})=>{
        if(location.origin!==origin || new RegExp(blocked,'i').test(document.body?.innerText||''))return true
        const route=new RegExp(path)
        const urls=[...document.links].filter(a=>a.origin===origin && a.getClientRects().length && route.test(a.pathname)).map(a=>a.origin+a.pathname+(/^(?:\?postid=\d+|\?highlightType=campus&jobUnionId=\d+)$/.test(a.search)?a.search:''))
        return urls.length>0 && urls.sort().join('|')!==key
      },{key,path,origin,blocked},{timeout:12500})
    }catch(e){if(!/timeout|timed out/i.test(e.message))throw e;stop='timeout';break}
  }
  return {pages,stop,total:cards.size,rows:[...cards.values()].filter(([,title])=>/产品|运营|增长|社区|创作者|交互|用户研究|用户调研|寒假|冬季|AIGC|product|growth|community|marketing|creator/i.test(title)&&!/工程师|开发实习|算法实习|视觉设计师|销售经理|产品设计师/i.test(title))}
}

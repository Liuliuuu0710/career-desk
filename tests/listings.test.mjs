import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
import {runInNewContext} from 'node:vm'
import test from 'node:test'

const origin='https://careers.example.org'
function fixture(pages, options={}) {
  let index=0
  const env = { location:{origin}, document:{
    get body(){return {innerText:options.gate===index?'请先登录':'实习'}},
    get links(){return pages[index].map(([id,title])=>({origin,pathname:'/intern/position/'+id+'/detail',innerText:title,getClientRects:()=>[{}]}))},
    querySelector:()=>({getClientRects:()=>[{}],getAttribute:()=>String(index===pages.length-1)})
  }}
  const collect=runInNewContext(readFileSync(new URL('../listings.js',import.meta.url),'utf8')+';collectListings',env)
  const page={
    evaluate:(callback,arg)=>callback(arg),
    async click(selector){assert.ok(selector.includes('pagination-next'));index++},
    async waitForFunction(f,arg){if(!f(arg))throw Error('timed out')}
  }
  return collect(page,origin,options.limit||80)
}
const a=[1,'AI产品经理实习生'],b=[2,'海外社区增长实习生'],c=[3,'产品开发实习生']
test('overlapping pages deduplicate by link before filtering',async()=>{
 const result=await fixture([[a,c],[a,b]])
 assert.equal(result.total,3);assert.equal(result.pages,2);assert.equal(result.rows.length,2);assert.equal(result.stop,'end')
})
test('repeated, stale and gated lists are not treated as completed',async()=>{
 assert.equal((await fixture([[a],[b],[a]])).stop,'repeat')
 assert.equal((await fixture([[a],[a]])).stop,'timeout')
 assert.equal((await fixture([[a],[b]],{gate:1})).manual,true)
 assert.equal((await fixture([[a],[b]],{limit:1})).stop,'limit')
 assert.equal((await fixture([[]])).stop,'empty')
})

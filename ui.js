const $=id=>document.getElementById(id), role=location.pathname.slice(1), roles={publisher:'Publisher',company:'AI company',management:'Management'},desc={publisher:'Add your websites, manage plugin keys and see how much each site earns.',company:'Choose a subscription, request licensed pages and track your remaining credits.',management:'Review accounts, sites, subscriptions and the revenue split across CrawlPay.'}
const storage='cp4-'+role, esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),money=v=>'₹'+(v/1000).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:3}),date=t=>new Date(t*1000).toLocaleString()
let token=sessionStorage.getItem(storage),data,tab='Overview',selected,busy=false
const owner=role==='management', pub=role==='publisher', ai=role==='company'
const button=(label,act,cls='alt')=>'<button type="button" class="'+cls+'" data-act="'+act+'">'+label+'</button>'
const pill=(txt,w=false)=>'<span class="tag '+(w?'warn':'')+'">'+esc(txt)+'</span>'
const panel=(title,body)=>'<section><h2>'+title+'</h2>'+body+'</section>'
const stats=arr=>'<div class="grid stats">'+arr.map(([a,b])=>'<article><small>'+a+'</small><strong>'+b+'</strong></article>').join('')+'</div>'
const table=(head,rows)=>rows.length?'<table><thead><tr>'+head.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table>':'<p>No records yet.</p>'
function msg(t,secret){$('msg').innerHTML=t?esc(t)+(secret?' <code>'+esc(secret)+'</code>':'')+button('Dismiss','clear'):'';if(t)scrollTo(0,0)}
function signout(){sessionStorage.removeItem(storage);location.reload()}
async function api(path,body){
 const res=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Session':token||''},body:JSON.stringify(body)})
 const j=await res.json()
 if(res.status===401&&token)signout()
 if(!res.ok)throw Error(typeof j.detail==='string'?j.detail:'Please check your input and try again.')
 return j
}
function landing(){
 $('app').innerHTML='<div class="hero"><h1>Choose your workspace</h1><p>Manage licensed web access from the portal that matches your role.</p></div><div class="grid">'+Object.keys(roles).map((k,i)=>'<article><span class="symbol">'+['◎','◇','▦'][i]+'</span><h2>'+roles[k]+'</h2><p>'+desc[k]+'</p><a class="btn" href="/'+k+'">'+(i===2?'Owner sign in':'Open portal')+' →</a></article>').join('')+'</div>'
}
function login(reg=false){
 $('app').innerHTML='<div class="login"><a href="/">← All portals</a><br><br>'+panel(roles[role]+(reg?' registration':' sign in'),'<p>'+(owner?'Use the owner password you created on the server.':desc[role])+'</p><form id="auth" data-mode="'+(reg?'register':'login')+'"><label>Username<input name="name" autocomplete="username" required pattern="[A-Za-z0-9_\\-]{3,40}" '+(owner?'value="owner" readonly':'placeholder="3–40 letters, numbers, _ or -"')+'></label><label>Password<input type="password" name="password" required minlength="12" maxlength="128" placeholder="At least 12 characters" autocomplete="'+(reg?'new-password':'current-password')+'"></label><div class="row"><button>'+(reg?'Create account':'Sign in')+'</button>'+(owner?'':button(reg?'Back to sign in':'Create account',reg?'login':'register'))+'</div></form>')+'</div>'
}
function members(list){
 return panel('Account directory',table(['Profile','Role','Email','Status','Access'],list.map(m=>[esc(m.display)+'<br><small>@'+esc(m.name)+'</small>',roles[m.role],esc(m.email)||'—',pill(m.active?'Active':'Suspended',!m.active),button(m.active?'Suspend':'Restore','/members/'+m.id+'/'+(m.active?'suspend':'restore'),m.active?'danger':'alt')])))
}
function proof(s){
 const c=esc(s.challenge),url='/sites/'+s.id+'/',host=esc(s.domain)
 return '<h3>Verify website control</h3><details open><summary>WordPress plugin · no DNS change</summary><p>Open Settings → CrawlPay Shield. Paste this public code into step 1 and save it.</p><code>CP5-'+c+'</code><p>'+button('Verify WordPress',url+'wordpress','primary')+'</p></details>'+
 '<details><summary>HTML meta tag</summary><p>Place inside the homepage &lt;head&gt;.</p><code>&lt;meta name="crawlpay-verification" content="'+c+'"&gt;</code><p>'+button('Check meta tag',url+'meta')+'</p></details>'+
 '<details><summary>Verification file</summary><p>Upload the downloaded file to the root of '+host+' without renaming it.</p><a download="crawlpay-'+c+'.txt" href="data:text/plain;charset=utf-8,crawlpay%3D'+c+'">Download text file</a> '+button('Check file',url+'file')+'</details>'+
 '<details><summary>DNS TXT</summary><p>Use TXT, not CNAME. Name <code>_crawlpay.'+host+'</code><br>Value <code>crawlpay='+c+'</code></p>'+button('Verify DNS',url+'verify')+'</details>'
}
function connection(s){
 return !s.paired?'No plugin key':!s.seen?'Awaiting connection test':'Last report '+date(s.seen)+' · Strict access '+(s.enabled?'on':'off')
}
function sites(){
 const add=pub?panel('Add a website','<form id="domain"><label>Homepage address<input name="domain" required placeholder="https://example.com"></label><button>Add website</button></form><p>Choose WordPress, a meta tag, a text file or DNS after adding the site.</p>'):''
 return add+panel('Websites and revenue',data.sites.map(s=>{
 const base='/sites/'+s.id+'/'
 const actions=s.verified?button(s.paired?'Rotate key':'Create plugin key',base+'rotate')+(s.paired?button('Revoke',base+'revoke','danger'):''):proof(s)
 return '<div class="line"><div class="row"><b>'+esc(s.domain)+' · #'+s.id+' · '+esc(s.display)+'</b>'+pill(s.domain.endsWith('.test')?'Sample':s.verified?'Verified '+(s.method||''):'Awaiting verification',!s.verified)+'</div><p>'+s.paid+' paid pages · '+money(s.revenue)+' earned · '+connection(s)+'</p>'+(pub?actions:'')+'</div>'
 }).join('')||'<p>No sites yet.</p>')
}
function security(){
 const rows=data.signals||[], count=k=>rows.filter(e=>e.kind===k).reduce((n,e)=>n+e.total,0)
 const labels={verified:'Checks passed',blocked:'Unpaid requests denied',captcha_failed:'Failed human checks',invalid_ticket:'Ticket rejected or unavailable',challenge:'Challenges shown',human_page:'Verified session requests'}
 return stats(Object.entries(labels).map(([k,v])=>[v,count(k)]))+
 panel('Protection status',table(['Website','Connection'],data.sites.map(s=>[esc(s.domain),connection(s)])))+
 panel('Plugin reports · 30 UTC days','<p>Counts are reported events, not unique people. No report can mean the plugin is offline. Refresh for current totals.</p>'+table(['Domain','Event','Count','Last report'],rows.map(e=>[esc(e.domain),labels[e.kind],e.total,date(e.last)])))
}
function plans(){
 return (ai?'<div class="grid">'+Object.entries(data.plans).map(([n,q])=>'<article><h2>'+n+'</h2><strong>'+money(q*100)+'</strong><p>'+q.toLocaleString()+' pages · 30 days</p>'+button('Buy '+n,'buy-'+n,'primary')+'</article>').join('')+'</div>':'')+panel('Subscriptions',table(['Company','Plan','Purchase','Credits left','Expires'],data.packs.map(p=>[esc(p.display),Object.keys(data.plans).find(n=>data.plans[n]===p.qty),money(p.qty*100),p.until*1000>Date.now()?p.available:'Expired',date(p.until)])))
}
function access(){
 const opts=data.sites.map(s=>'<option value="'+s.id+'">'+esc(s.domain)+' · #'+s.id+'</option>').join('')
 return panel('Request a licensed page',opts?'<form id="access"><label>Verified website<select name="site">'+opts+'</select></label><label>Exact page path<input name="path" required value="/article/"></label><button value="/ticket">Issue one-use ticket</button> <button class="alt" value="/demo/success">Test success</button> <button class="alt" value="/demo/fail">Test failure</button></form><p>Tests use sample .test sites only. For WordPress, send the ticket in X-CrawlPay-Ticket within 120 seconds.</p>':'<p>Create a publisher account in the publisher portal first. Its sample site will appear here.</p>')
}
function activity(limit=100){
 return panel('Crawl activity',table(['Time','AI company','Site','Status',ai?'Credits charged':'Publisher share'],data.events.slice(0,limit).map(e=>[date(e.ts),esc(e.buyer),esc(e.domain),pill(e.state,e.state!=='paid')+(e.flag?' · review':''),ai?Number(e.state==='paid'):money(e.state==='paid'?80:0)])))
}
function payouts(){
 return panel('Publisher withdrawals',(pub?'<p>Available '+money(data.balance)+'</p>'+button('Simulate full withdrawal','/payout','primary'):'')+table(['Time','Publisher','Amount'],data.payouts.map(p=>[date(p.ts),esc(p.display),money(p.amount)])))
}
function profile(){
 const m=data.me
 return panel('My profile','<p>'+roles[role]+' · @'+esc(m.name)+'</p><form id="profile"><label>'+(ai?'Company name':'Display name')+'<input name="display" value="'+esc(m.display)+'" required maxlength="70"></label><label>Contact email<input type="email" name="email" value="'+esc(m.email)+'" maxlength="120"></label><button>Save profile</button></form>')
}
function overview(){
 const t=data.totals
 if(ai)return stats([['Available credits',data.credits],['Plans purchased',data.packs.length],['Verified sites',data.sites.length]])+panel('Buyer tools',button('Buy subscription','tab-Subscriptions','primary')+' '+button('Request page','tab-Access'))+activity(8)
 if(pub)return stats([['Available balance',money(data.balance)],['Total earned',money(t.earned)],['Paid pages',t.paid],['Websites',data.sites.length]])+panel('Publisher tools',button('Manage websites','tab-Websites','primary')+' '+button('Withdrawals','tab-Withdrawals'))+activity(8)
 return stats([['Platform commission',money(t.fee)],['Gross usage',money(t.gross)],['Publisher share',money(t.earned)],['Reserve',money(t.reserve)]])+stats([['Publishers',data.members.filter(m=>m.role==='publisher').length],['AI companies',data.members.filter(m=>m.role==='company').length],['Paid pages',t.paid],['Outstanding',money(data.balance)]])+activity(8)
}
function render(){
 const tabs=owner?['Overview','Accounts','Websites','Security','Subscriptions','Activity','Withdrawals','Profile']:pub?['Overview','Websites','Security','Activity','Withdrawals','Profile']:['Overview','Subscriptions','Access','Activity','Profile']
 $('account').innerHTML=button('Sign out','out')
 $('app').innerHTML='<div class="row"><div><p>'+roles[role]+' portal</p><h1>'+esc(data.me.display)+'</h1></div>'+button('Refresh','refresh')+'</div><nav>'+tabs.map(n=>button(n,'tab-'+n,n===tab?'active':'')).join('')+'</nav>'+({Overview:overview,Accounts:()=>members(data.members),Websites:sites,Security:security,Subscriptions:plans,Activity:activity,Withdrawals:payouts,Profile:profile,Access:access}[tab])()
}
async function load(){data=await api('/dashboard');if(data.me.role!==role)return signout();render()}
async function run(fn){if(busy)return;busy=true;try{msg('');await fn()}catch(e){msg(e.message)}finally{busy=false}}
document.addEventListener('submit',e=>{e.preventDefault();let f=e.target,d=Object.fromEntries(new FormData(f)),action=e.submitter?.value
run(async()=>{
 if(f.id==='auth'){token=(await api('/account/'+f.dataset.mode,{...d,role})).token;sessionStorage.setItem(storage,token)}
 if(f.id==='domain'){await api('/sites',d);msg('Website added. Choose how to verify it below.')}
 if(f.id==='profile'){await api('/profile',d);msg('Profile saved.')}
 if(f.id==='access'){d.site=Number(d.site);const result=await api(action||'/ticket',d);msg(result.ticket?'Copy this ticket privately.':'Test result · '+result.state,result.ticket)}
 await load()
})})
document.addEventListener('click',e=>{let a=e.target.dataset.act;if(!a)return
run(async()=>{
 if(a==='clear')return
 if(a==='out'){await api('/logout',{});return signout()}
 if(['register','login'].includes(a))return login(a==='register')
 if(a.startsWith('tab-')){tab=a.slice(4);return load()}
 if(a.startsWith('buy-')){selected=a.slice(4);$('order').textContent=selected+' · '+data.plans[selected]+' credits for '+money(data.plans[selected]*100);return $('checkout').showModal()}
 if(a==='cancel')return $('checkout').close()
 if(a==='pay'){$('checkout').close();await api('/credits',{plan:selected});msg('Simulated purchase completed.')}
 if(a.startsWith('/')){
 if(!/(verify|wordpress|meta|file)$/.test(a)&&!confirm('Confirm this action? Existing plugin keys are invalidated when rotated or revoked.'))return
 const res=await api(a,{});msg(res.secret?'Copy this plugin key privately. It is shown once.':res.verified?'Website verified. Create a plugin key when you have a reachable gateway.':'Saved.',res.secret)}
 await load()
})})
if(!roles[role])landing();else if(token)run(load);else login()

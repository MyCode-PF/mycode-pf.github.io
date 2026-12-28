(() => {
  const el = id => document.getElementById(id);
  const fmt = v => Number(v).toLocaleString('zh-CN');
  const make = (tag, cls, text) => { const n=document.createElement(tag); if(cls)n.className=cls; if(text!==undefined)n.textContent=text; return n; };
  const empty = root => root.replaceChildren(make('p','stats-note','暂无数据'));
  function list(id,data){
    const root=el(id); root.replaceChildren(); if(!data.length){empty(root);return;}
    const sum=data.reduce((n,x)=>n+x.value,0);
    data.forEach(({label,value}) => {
      const row=make('div','stats-row'), cap=make('div','stats-row-label');
      cap.append(make('span','',label),make('strong','',fmt(value)+(sum?' · '+Math.round(value/sum*100)+'%':'')));
      const track=make('div','stats-track'), bar=make('i');bar.style.width=(sum?value/sum*100:0)+'%';track.append(bar);row.append(cap,track);root.append(row);
    });
  }
  function trend(data){
    const root=el('stats-daily');root.replaceChildren();if(!data.length){empty(root);return;}
    const max=Math.max(1,...data.flatMap(x=>[x.visits,x.views]));
    data.forEach(({day,visits,views})=>{
      const col=make('div','stats-day'), pair=make('div','stats-bar-pair'), a=make('i'),b=make('i');
      a.style.height=100*visits/max+'%';b.style.height=100*views/max+'%';pair.append(a,b);
      col.title=day+' · 访问 '+fmt(visits)+' · 浏览 '+fmt(views);col.setAttribute('aria-label',col.title);
      col.append(pair,make('small','',day.slice(5)));root.append(col);
    });
  }
  let snapshot;
  function render(){
    const d=snapshot?.periods?.[el('stats-period').value]; if(!d)return;
    el('stats-visits').textContent=fmt(d.visits);el('stats-views').textContent=fmt(d.views);
    el('stats-status').textContent=d.start+' 至 '+d.end+'（北京时间） · 更新于 '+new Date(snapshot.updated_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})+(Date.now()-Date.parse(snapshot.updated_at)>4*3600e3?' · 暂为最近一次可用统计':'');
    trend(d.daily);list('stats-pages',d.pages);list('stats-sources',d.sources);list('stats-devices',d.devices);
  }
  el('stats-period').addEventListener('change',render);
  async function read(url){const r=await fetch(url,{credentials:'omit',cache:'no-cache'});if(!r.ok)throw Error('Unavailable');const data=await r.json();if(!data.periods?.['30']||!data.updated_at)throw Error('Invalid data');return data;}
  (async()=>{try{snapshot=await read('https://raw.githubusercontent.com/MyCode-PF/mycode-pf.github.io/refs/heads/analytics-data/analytics.json');}catch{try{snapshot=await read('/assets/blog-stats.json');}catch{el('stats-status').textContent='暂时无法读取统计，稍后刷新试试。';return;}}render();})();
})();

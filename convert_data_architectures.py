from pathlib import Path
import sys, html, re, json, shutil

sys.path.insert(0, str(Path(__file__).parent / ".pdfdeps"))
import pymupdf as fitz
from recover_text import extract_rows, make_corrector

root = Path(__file__).parent
source = Path(r"F:/projects/Data/Deciphering data architect/James Serra - Deciphering Data Architectures_FA.pdf")
out = root / "data-architectures"
out.mkdir(exist_ok=True)
(out / "images").mkdir(exist_ok=True)
doc = fitz.open(source)
esc = html.escape
css = (root / "chip-huyen/index.html").read_text(encoding="utf-8").split("<style>",1)[1].split("</style>",1)[0]
css += """
.book{padding:clamp(8px,2vw,24px)}.book img{width:100%;max-width:100%;height:auto;display:block;margin:0 auto}
.book .figure{margin:18px 0;text-align:center}
.book .prose{margin:.5em 0 1.13em}
.book .figure img{width:auto;max-width:100%;height:auto}
.book .page-content{overflow-wrap:anywhere}
.contents a[hidden]{display:none}
"""
pages, headings = [], []
cache={}
correct=make_corrector(root / "chip-huyen/index.html")
for i, page in enumerate(doc, 1):
    rows=[(y,correct(t),size) for y,t,size in extract_rows(doc,page,cache)]
    figures=[]
    for j,b in enumerate(page.get_text("dict")["blocks"]):
        if b["type"]!=1:continue
        rect=fitz.Rect(b["bbox"])
        if rect.get_area()>page.rect.get_area()*.8:continue
        name=f"figure-{i}-{j}.{b.get('ext','png')}"
        (out/"images"/name).write_bytes(b["image"])
        figures.append((rect.y0, f'<figure class="figure"><img loading="lazy" src="images/{name}" alt="تصویر صفحه {i}"></figure>'))
    events=[]
    paragraph=[]
    last_y=None
    def flush():
        if paragraph:
            events.append((paragraph[0][0],'<p class="prose">'+esc(" ".join(t for _,t in paragraph))+'</p>'))
            paragraph.clear()
    for j,(y,t,size) in enumerate(rows):
        if not t.strip() or re.fullmatch(r"[\s.،ً]+",t):continue
        heading=size>=11.8 and len(t)<110
        if heading:
            flush()
            ident=f"h-{i}-{j}"
            events.append((y,f'<h3 id="{ident}" class="section-heading">{esc(t)}</h3>'))
            headings.append((i,ident,t))
        else:
            if last_y is not None and (y-last_y>size*1.85 or any(last_y<fy<y for fy,_ in figures)):flush()
            paragraph.append((y,t))
        last_y=y
    flush()
    content="".join(v for _,v in sorted(events+figures,key=lambda v:v[0]))
    pages.append(f'<section class="book-page" id="p-{i}" data-page="{i}"><div class="page-content">{content}</div><div class="page-foot"><span>صفحه {i} از {len(doc)}</span><button class="page-original" data-pdf-page="{i}">▣ نمایش صفحه اصلی</button></div></section>')

nav = []
for i, ident, title in headings:
    nav.append(f'<a class="toc-chapter" href="#{ident}" data-page="{i}"><span class="chapter-counter">{i}</span><span>{esc(title)}</span></a>')
if not nav:
    nav = [f'<a class="toc-chapter" href="#p-{i}" data-page="{i}">صفحه {i}</a>' for i in range(1,len(doc)+1)]
title = "رمز گشایی از معماری داده"
template = r"""<!doctype html>
<html lang="fa" dir="rtl" data-pdfpages="COUNT"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>رمز گشایی از معماری داده | James Serra</title><style>CSS</style></head>
<body><div id="progress-track"><div id="progress-bar"></div></div>
<aside class="side" id="side"><div class="brand"><div class="brand-over">DATA ARCHITECTURES</div><h2>TITLE</h2><p>James Serra</p></div>
<div class="side-search"><input id="nav-search" placeholder="جست‌وجو در فهرست"><div class="mini"><span>فهرست مطالب</span><span>COUNT صفحه</span></div></div>
<nav class="contents">NAV</nav><div class="sidebar-foot">کتاب‌خوان فارسی</div></aside>
<div class="scrim" id="scrim"></div>
<div class="shell"><header class="topbar"><div class="topbar-info" id="current">صفحه ۱</div><div class="tools">
<button class="tool" id="menu-btn">☰</button><button class="tool" id="search-focus">جست‌وجو</button>
<button class="tool" id="font-down">A−</button><button class="tool" id="font-up">A+</button>
<button class="tool" id="theme">◐</button><button class="tool" data-pdf-page="1">PDF</button></div></header>
<main class="reading"><div class="hero"><div class="eyebrow">PERSIAN READER</div><h1>TITLE</h1>
<div class="english">Deciphering Data Architectures</div><p class="subtitle">James Serra — کتاب‌خوان فارسی</p>
<div class="pills"><span class="pill">COUNT صفحه</span><span class="pill">جست‌وجو و فهرست</span></div>
<div class="hero-actions"><a class="action" href="#p-1">شروع مطالعه</a><button class="action secondary" id="resume">ادامه مطالعه</button><button class="action secondary" id="jump">رفتن به صفحه</button></div></div>
<div class="search-card"><label for="search">جست‌وجو در متن کتاب</label><div class="search-row"><input id="search" placeholder="عبارت مورد نظر"><button id="find">جست‌وجو</button></div><div id="results"></div></div>
<article class="book">PAGES</article></main></div>
<div class="modal" id="modal" aria-hidden="true"><div class="modal-box"><div class="modal-head"><button class="tool" id="close">بستن</button><button class="tool" id="prev">قبلی</button><span id="pdf-num"></span><button class="tool" id="next">بعدی</button><a id="download" href="source.pdf" download>دریافت PDF</a></div><iframe id="pdf-frame" title="PDF original"></iframe></div></div>
<script>
const $=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)], count=COUNT;
let font=18, current=1, pdfPage=1;
const store=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}}, read=k=>{try{return localStorage.getItem(k)}catch(e){return null}};
const key='data-architectures-reader';
function theme(t){document.documentElement.dataset.theme=t;store(key+'-theme',t)}
theme(read(key+'-theme')||'light');$('#theme').onclick=()=>theme(document.documentElement.dataset.theme==='dark'?'light':'dark');
function resize(n){font=Math.max(14,Math.min(30,n));document.documentElement.style.setProperty('--reader-font',font+'px');store(key+'-font',font)}
resize(Number(read(key+'-font'))||18);$('#font-up').onclick=()=>resize(font+1);$('#font-down').onclick=()=>resize(font-1);
function go(n){n=Math.max(1,Math.min(count,Number(n)||1));$('#p-'+n).scrollIntoView({behavior:'smooth'});closeMenu()}
$('#resume').onclick=()=>go(read(key+'-page')||1);$('#jump').onclick=()=>{let n=prompt('شماره صفحه (۱ تا '+count+')');if(n)go(n)};
function closeMenu(){$('#side').classList.remove('open');$('#scrim').classList.remove('show')}
$('#menu-btn').onclick=()=>{$('#side').classList.toggle('open');$('#scrim').classList.toggle('show')};$('#scrim').onclick=closeMenu;all('.contents a').forEach(a=>a.onclick=closeMenu);
let scheduled=false;
function progress(){const h=document.documentElement;$('#progress-bar').style.width=(h.scrollHeight>h.clientHeight?100*h.scrollTop/(h.scrollHeight-h.clientHeight):0)+'%';
let p=document.elementFromPoint(Math.max(20,Math.round((innerWidth-(innerWidth>760?306:0))/2)),Math.min(150,innerHeight-20))?.closest('.book-page');
if(p){current=Number(p.dataset.page);$('#current').textContent='صفحه '+current+' از '+count;store(key+'-page',current);let active=null;for(const a of all('.contents a'))if(Number(a.dataset.page)<=current)active=a;all('.contents a').forEach(a=>a.classList.toggle('active',a===active))}scheduled=false}
addEventListener('scroll',()=>{if(!scheduled){scheduled=true;requestAnimationFrame(progress)}},{passive:true});
const norm=s=>s.toLowerCase().replace(/ي|ى/g,'ی').replace(/ك/g,'ک').replace(/[\u200c\u200e\u200f\s]/g,'').trim();
$('#nav-search').oninput=e=>{let q=norm(e.target.value);all('.contents a').forEach(a=>a.hidden=!norm(a.textContent).includes(q))};
const index=all('.book-page').map(p=>({n:Number(p.dataset.page),text:norm(p.querySelector('.page-content').textContent)}));
function snippet(s,q){let pos=norm(s).indexOf(q),n=0,i=0;for(;i<s.length&&n<pos;i++)if(norm(s[i]))n++;return (i>35?'…':'')+s.slice(Math.max(0,i-35),i+q.length+65)+'…'}
function search(){let q=norm($('#search').value),r=$('#results');r.replaceChildren();if(q.length<2){r.classList.remove('open');return}let hits=index.filter(x=>x.text.includes(q));r.classList.add('open');let note=document.createElement('p');note.className='result-note';note.textContent=hits.length+' صفحه یافت شد';r.append(note);for(const x of hits.slice(0,100)){let b=document.createElement('button');b.className='result-item';let p=$('#p-'+x.n).querySelector('.page-content').textContent;b.textContent='صفحه '+x.n+' — '+snippet(p,q);b.onclick=()=>go(x.n);r.append(b)}}
$('#find').onclick=search;$('#search').oninput=search;$('#search').onkeydown=e=>{if(e.key==='Enter'){search();$('#results button')?.click()}};$('#search-focus').onclick=()=>{$('#search').scrollIntoView();$('#search').focus()};
function show(n){pdfPage=Math.max(1,Math.min(count,Number(n)||1));$('#pdf-num').textContent=pdfPage;$('#pdf-frame').src='source.pdf#page='+pdfPage+'&zoom=page-fit';$('#modal').classList.add('open');$('#modal').setAttribute('aria-hidden','false');document.body.style.overflow='hidden'}
function close(){if(!$('#modal').classList.contains('open'))return;$('#modal').classList.remove('open');$('#modal').setAttribute('aria-hidden','true');$('#pdf-frame').src='about:blank';document.body.style.overflow=''}
document.addEventListener('click',e=>{let b=e.target.closest('[data-pdf-page]');if(b)show(b.dataset.pdfPage)});$('#close').onclick=close;$('#prev').onclick=()=>show(pdfPage-1);$('#next').onclick=()=>show(pdfPage+1);$('#modal').onclick=e=>{if(e.target===$('#modal'))close()};addEventListener('keydown',e=>{if(e.key==='Escape'){close();closeMenu()}});progress();
</script></body></html>"""
for token, value in [("CSS",css),("COUNT",str(len(doc))),("TITLE",title),("NAV","".join(nav)),("PAGES","\n".join(pages))]:
    template = template.replace(token,value)
(out / "index.html").write_text(template,encoding="utf-8")
shutil.copyfile(source,out / "source.pdf")
print(f"Created {len(doc)} pages, {len(headings)} headings in {out}")

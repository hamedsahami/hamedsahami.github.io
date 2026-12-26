import sys, struct, unicodedata as ud, collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent / ".pdfdeps"))
import pymupdf as fitz
from fontTools.ttLib import TTFont
from io import BytesIO
import re, json
from html.parser import HTMLParser

def normalize_fa(s):
    return s.translate(str.maketrans({"ي":"ی","ى":"ی","ك":"ک","ە":"ه","ھ":"ه","ں":"ن"}))

WORD = r"[\u0621-\u063a\u0641-\u064a\u066e-\u06d3\u06fa-\u06fc\u200c]+"

class ReferenceText(HTMLParser):
    def __init__(self):
        super().__init__();self.skip=0;self.words=collections.Counter()
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.skip+=1
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.skip:self.skip-=1
    def handle_data(self,data):
        if not self.skip:
            for w in re.findall(WORD,normalize_fa(data)):
                if len(w)>1:self.words[w.replace("\u200c","")]+=1

def make_corrector(reference):
    parser=ReferenceText()
    parser.feed(reference.read_text(encoding="utf8"))
    other=reference.parent.parent / "apache-airflow/index.html"
    if other.exists():parser.feed(other.read_text(encoding="utf8"))
    corrections_file=Path(__file__).parent / "persian_corrections.json"
    corrections=json.loads(corrections_file.read_text(encoding="utf8")) if corrections_file.exists() else {}
    correction_keys=sorted(corrections,key=len,reverse=True)
    try:
        from wordfreq import top_n_list
        for rank,w in enumerate(top_n_list("fa",100000)):
            w=normalize_fa(w).replace("\u200c","")
            if re.fullmatch(WORD,w) and len(w)>1:
                parser.words[w]+=max(1,int(2500/(rank+10)**.55))
    except ImportError:
        pass
    groups=["سش","بپتثنئیٮ","جچحخ","رزژذ","کگ","عغ","دذ","صض","طظ"]
    table={ord(c):g[0] for g in groups for c in g}
    skeleton=lambda w:w.translate(table).replace("\u200c","")
    buckets=collections.defaultdict(list)
    for w,n in parser.words.items():buckets[skeleton(w)].append((w,n))
    shorter=collections.defaultdict(set)
    for key in buckets:
        if len(key)<=20:
            for j in range(len(key)):shorter[key[:j]+key[j+1:]].add(key)
    def correct_word(w):
        plain=w.replace("\u200c","")
        n=parser.words.get(plain,0)
        if n>=2 and "ٮ" not in plain:return w
        candidates=buckets.get(skeleton(plain),[])
        if not candidates:
            for suffix in ("سازی","گیری","گذاری","هایی","های","ها","ترین","تر","مان","تان","شان","ی"):
                if plain.endswith(suffix) and len(plain)>len(suffix)+2:
                    stem=plain[:-len(suffix)]
                    fixed=correct_word(stem)
                    if fixed!=stem:return fixed+suffix
            if "ٮ" in plain or "ں" in plain:
                key=skeleton(plain)
                keys=set(shorter.get(key,()))
                keys.update(key[:j]+key[j+1:] for j in range(len(key)))
                possible=[v for k in keys for v in buckets.get(k,())]
                if possible:
                    best,freq=max(possible,key=lambda x:x[1])
                    if freq>=8:return best
            return w
        def distance(v):
            return sum(a!=b for a,b in zip(plain,v))
        best,frequency=max(candidates,key=lambda x:(-distance(x[0]),x[1]))
        if best!=plain and frequency>=3 and (not n or frequency>=n*8):
            return best
        return w
    def correct(s):
        s=normalize_fa(s)
        for key in correction_keys:
            if key in s:s=s.replace(key,corrections[key])
        return re.sub(WORD,lambda m:correct_word(m.group()),s)
    return correct

def shaped_map(data):
    font=TTFont(BytesIO(data),lazy=False)
    names=font.getGlyphOrder()
    values={}
    for cp,name in (font.getBestCmap() or {}).items():
        s=ud.normalize("NFKC",chr(cp))
        if s and all(ord(c)<128 or 0x600<=ord(c)<=0x6ff for c in s):
            values.setdefault(name,s)
    if "GSUB" in font:
        lookups=font["GSUB"].table.LookupList.Lookup
        for _ in range(5):
            changed=False
            for lookup in lookups:
                for sub in lookup.SubTable:
                    typ=lookup.LookupType
                    if typ==7:
                        typ=sub.ExtensionLookupType
                        sub=sub.ExtSubTable
                    if typ==1:
                        for a,b in sub.mapping.items():
                            if a in values and b not in values:
                                values[b]=values[a];changed=True
                    elif typ==4:
                        for first,ligs in sub.ligatures.items():
                            for lig in ligs:
                                seq=[first]+list(lig.Component)
                                if lig.LigGlyph not in values and all(n in values for n in seq):
                                    values[lig.LigGlyph]="".join(values[n] for n in seq);changed=True
            if not changed:break
    return {i:values[n] for i,n in enumerate(names) if n in values}

def glyph_map(data):
    H=lambda o:struct.unpack_from(">H",data,o)[0]
    I=lambda o:struct.unpack_from(">I",data,o)[0]
    tables={data[12+i*16:16+i*16]:I(20+i*16) for i in range(H(4))}
    if b"cmap" not in tables:return {}
    o=tables[b"cmap"]; inv={}
    def put(g,c):
        if not g:return
        s=ud.normalize("NFKC",chr(c))
        if len(s)==1 and (0x600<=ord(s)<=0x6ff or ord(s)<128):
            inv.setdefault(g,s)
        elif s and all(0x600<=ord(x)<=0x6ff for x in s):
            inv.setdefault(g,s)
    for j in range(H(o+2)):
        plat=H(o+4+8*j); z=o+I(o+8+8*j); fmt=H(z)
        if plat not in (0,3):continue
        if fmt==4:
            seg=H(z+6)//2; ends=z+14; starts=ends+2*seg+2; dels=starts+2*seg; ros=dels+2*seg
            for k in range(seg):
                start=H(starts+2*k); delta=H(dels+2*k); ro=H(ros+2*k)
                for c in range(start,min(H(ends+2*k)+1,65535)):
                    g=(c+delta)&65535 if not ro else H(ros+2*k+ro+2*(c-start))
                    if ro and g:g=(g+delta)&65535
                    put(g,c)
        elif fmt==12:
            for k in range(I(z+12)):
                a,e,g=struct.unpack_from(">III",data,z+16+12*k)
                for c in range(a,e+1):put(g+c-a,c)
    return inv

def extract_rows(doc,page,cache):
    fonts={}
    for ft in page.get_fonts(full=True):
        x=ft[0]; name=ft[3].split("+")[-1]
        if x not in cache:
            try:
                data=doc.extract_font(x)[3]
                # Word strips GSUB from embedded fonts. The installed Calibri
                # has matching glyph IDs and outlines and retains GSUB.
                fontfiles={"Calibri":"calibri.ttf","Calibri-Light":"calibril.ttf",
                           "Calibri-Bold":"calibrib.ttf","Calibri-Italic":"calibrii.ttf"}
                full=Path("C:/Windows/Fonts") / fontfiles.get(name,"__missing__")
                if full.exists():
                    embedded=TTFont(BytesIO(data))
                    installed=TTFont(full)
                    def signature(f,g):
                        c,e,fl=f["glyf"][f.getGlyphName(g)].getCoordinates(f["glyf"])
                        return tuple(c),tuple(e),bytes(fl)
                    test=[g for g in (4465,4712,4750,5359,5623) if g<len(embedded.getGlyphOrder()) and g<len(installed.getGlyphOrder())]
                    if test and all(signature(embedded,g)==signature(installed,g) for g in test):
                        data=full.read_bytes()
                cache[x]=shaped_map(data)
            except Exception:cache[x]={}
        fonts[name]=cache[x]
    entries=[]
    for span in page.get_texttrace():
        if abs(span["dir"][1])>.1 or span["size"]<5 or span.get("opacity",1)<.05:continue
        mapping=fonts.get(span["font"],{})
        for u,g,origin,box in span["chars"]:
            x,y=origin
            mapped=mapping.get(g)
            if mapped is None:
                ch=chr(u) if 0<=u<=0x10ffff and (u!=32 or g==3) and g!=-1 else ""
            else: ch=mapped
            if ch=="ـ":continue
            if not ch:continue
            entries.append((y,x,ch,span["size"]))
    lines=collections.defaultdict(list)
    sizes=collections.defaultdict(list)
    # Most characters in a line share a baseline. Small positioning shifts
    # occur in Arabic shaping and should not produce separate paragraphs.
    counts=collections.Counter(round(y,1) for y,x,c,z in entries if c.strip())
    anchors=[]
    for y,n in counts.most_common():
        if not any(abs(y-a)<5 for a in anchors):anchors.append(y)
    for y,x,ch,size in entries:
        key=min(anchors,key=lambda a:abs(a-y)) if anchors else y
        if abs(key-y)>6:key=y
        lines[key].append((x,ch))
        sizes[key].append(size)
    import re
    result=[]
    for y in sorted(lines):
        s="".join(c for x,c in sorted(lines[y],reverse=True))
        s=re.sub(r"[ -~]+",lambda m:m.group()[::-1],s)
        s=re.sub(r"[\u0660-\u0669\u06f0-\u06f9]+",
                 lambda m:m.group()[::-1].translate(str.maketrans("٠١٢٣٤٥٦٧٨٩","۰۱۲۳۴۵۶۷۸۹")),s)
        s=s.translate(str.maketrans({"ي":"ی","ى":"ی","ك":"ک","ە":"ه","ھ":"ه"}))
        s=re.sub(r"\s+"," ",s).strip()
        if s:result.append((y,s,max(sizes[y])))
    return result

def extract_lines(doc,page,cache):
    return [s for _,s,_ in extract_rows(doc,page,cache)]

if __name__=="__main__":
    d=fitz.open(r"F:/projects/Data/Deciphering data architect/James Serra - Deciphering Data Architectures_FA.pdf")
    cache={}
    for l in extract_lines(d,d[5],cache)[:12]: print(ascii(l))

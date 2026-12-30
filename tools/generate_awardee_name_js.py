"""Regenerate the offline awardee-name comparison helper (print to stdout).

Only run with the project's locked Python and Unicode database. The generated
literal is embedded in the dashboard, not fetched or installed at runtime.
Using our own small canonical-normalization implementation avoids browser ICU
version skew for newly assigned characters and combining marks.
"""
from functools import lru_cache
import json
import sys
import unicodedata as u
from pathlib import Path

BEGIN = "// BEGIN GENERATED: awardee-name key, Unicode 15.0.0"
END = "// END GENERATED: awardee-name key"
TEMPLATE = r'''
// TABLES
// Alternating start/end-exclusive boundaries; the last run may end at 0x110000.
function nameSetHas(ends,n){
 let lo=0,hi=ends.length;
 while(lo<hi){const mid=(lo+hi)>>>1;if(ends[mid]<=n)lo=mid+1;else hi=mid;}
 return (lo&1)!==0;
}
function awardeeNameScalarCompare(a,b){
 let i=0,j=0;
 while(i<a.length&&j<b.length){
  const l=a.codePointAt(i),r=b.codePointAt(j);if(l!==r)return l-r;
  i+=l>65535?2:1;j+=r>65535?2:1;
 }
 return (a.length-i)-(b.length-j);
}
// Canonical decomposition is pre-expanded except for algorithmic Hangul.
// Order each contiguous run of non-starters by a *stable* combining-class sort.
function nameNFC(points){
 const ordered=[],marks=[];
 function flush(){
  marks.sort((a,b)=>nameCCC[a]-nameCCC[b]);for(const m of marks)ordered.push(m);marks.length=0;
 }
 function accept(n){if(nameCCC[n])marks.push(n);else{if(marks.length)flush();ordered.push(n);}}
 for(const n of points){
  const s=n-44032;
  if(s>=0&&s<11172){accept(4352+Math.floor(s/588));accept(4449+Math.floor((s%588)/28));if(s%28)accept(4519+s%28);}
  else if(nameDecomp[n]){for(const d of nameDecomp[n])accept(d);}
  else accept(n);
 }
 if(marks.length)flush();
 const out=[];let starter=-1,last=0;
 for(const n of ordered){
  const c=nameCCC[n]||0;
  if(starter>=0&&(last===0||last<c)){
   const a=out[starter];let composed;
   if(a>=4352&&a<4371&&n>=4449&&n<4470)composed=44032+(a-4352)*588+(n-4449)*28;
   else if(a>=44032&&a<55204&&(a-44032)%28===0&&n>4519&&n<4547)composed=a+n-4519;
   else composed=nameCompose[a*1114112+n];
   if(composed!==undefined){out[starter]=composed;continue;}
  }
  if(c===0)starter=out.length;
  out.push(n);last=c;
 }
 return out;
}
function awardeeNameKey(raw){
 if(typeof raw!=="string")return null;
 const input=[];for(const ch of raw){const n=ch.codePointAt(0);if(nameSetHas(nameVeto,n))return null;input.push(n);}
 const folded=[];
 for(const n of nameNFC(input)){const f=nameFold[n];if(f){for(const v of f)folded.push(v);}else folded.push(n);}
 const norm=nameNFC(folded);
 function collapsed(punctuation){
  let result="",space=false;
  for(const n of norm){
   if(nameSetHas(nameSpace,n)||(punctuation&&(n===44||n===46))){space=true;continue;}
   if(space&&result.length)result+=" ";space=false;result+=String.fromCodePoint(n);
  }
  return result;
 }
 const literal=collapsed(false);
 if(nameMissing.has(literal)||/^(?:n *\. *a|t *\. *b *\. *d|n *\/ *a)(?: *\.)?$/.test(literal))return null;
 if(!norm.some(n=>nameSetHas(nameAlpha,n)))return null;
 const key=collapsed(true);return nameMissing.has(key)?null:key;
}
'''


@lru_cache(maxsize=1)
def render():
    if sys.version_info[:2] != (3, 12) or u.unidata_version != "15.0.0":
        raise RuntimeError("Generate with locked CPython 3.12 and Unicode 15.0.0.")
    # Reuse the actual producer placeholder set; the shipped helper has no imports.
    from awardee_name_conflict_audit import _MISSING

    tables = {k: {} for k in ("nameDecomp", "nameCCC", "nameCompose", "nameFold")}
    limits = {k: [] for k in ("nameVeto", "nameSpace", "nameAlpha")}
    for n in range(0x110000):
        ch = chr(n)
        for k, present in (("nameVeto", u.category(ch) in {"Cc", "Cf", "Cs"} and not ch.isspace()),
                           ("nameSpace", ch.isspace()), ("nameAlpha", ch.isalpha())):
            if bool(len(limits[k]) % 2) != present:
                limits[k].append(n)
        if c := u.combining(ch):
            tables["nameCCC"][n] = c
        if (f := ch.casefold()) != ch:
            tables["nameFold"][n] = list(map(ord, f))
        if (d := u.decomposition(ch)) and not d.startswith("<"):
            tables["nameDecomp"][n] = list(map(ord, u.normalize("NFD", ch)))
            pair = [int(x, 16) for x in d.split()]
            if len(pair) == 2 and u.normalize("NFC", "".join(map(chr, pair))) == ch:
                tables["nameCompose"][pair[0] * 0x110000 + pair[1]] = n
    for ends in limits.values():
        if len(ends) % 2:
            ends.append(0x110000)
    decl = ["const " + name + "=" + json.dumps(data, separators=(",", ":")) + ";"
            for name, data in {**tables, **limits}.items()]
    decl.append("const nameMissing=new Set(" + json.dumps(sorted(_MISSING)) + ");")
    return BEGIN + "\n" + TEMPLATE.strip().replace("// TABLES", "\n".join(decl)) + "\n" + END


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    print(render())

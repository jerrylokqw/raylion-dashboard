import base64
import os
L=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'logo.b64')).read().strip() if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)),'logo.b64')) else open('/tmp/logo.b64').read().strip()
import json,html as _h,sys
J=json.load(open(sys.argv[1] if len(sys.argv)>1 else '/tmp/brief_data.json'))
E=lambda s:_h.escape(str(s),quote=True)
d=J['d']
cm=[tuple(x) for x in J['cm']]
brands=[tuple(x) for x in J['brands']]
lead=[tuple(x) for x in J.get('lead',[])]
sp=[tuple(x) for x in J['sp']]
fo=[tuple(x) for x in J['fo']]
advice=[(a,b,E(c)) for a,b,c in J['advice']]
news=[(E(a),b,E(c),E(x),E(y)) for a,b,c,x,y in J['news']]
summary=J.get('summary',[])
reminder=[E(x) for x in J.get('reminder',[])]
src=J.get('src',[])
def chip(v,good):
    c='#16A34A' if good else '#DC2626'; bg='#E8F6EC' if good else '#FCEAEA'
    return f'<span style="background:{bg};color:{c};font-size:12px;font-weight:700;padding:2px 7px;border-radius:10px">{"▲" if v>0 else "▼"} {abs(v)}%</span>'
def kpi(lab,val,ch,accent=False):
    return f'<div class="c kp"><div class="lb">{lab}</div><div class="bn" style="color:{"#FF3A12" if accent else "#141416"}">{val}</div><div>{ch} <span class="mu">较前日</span></div></div>'
gch=lambda v:f'<span style="background:#F0EFEC;color:#6B6970;font-size:12px;font-weight:700;padding:2px 7px;border-radius:10px">{"▲" if v>0 else "▼"} {abs(v)}%</span>'
mx=max(v for _,v in sp); fmx=max(v for _,v in fo)
bars=''.join(f'<div class="col"><div class="bv">{v}</div><div class="bar" style="height:{v/mx*80}px;background:{"#FF3A12" if i==6 else "#FFD3C4"}"></div><div class="bd {"on" if i==6 else ""}">{k}</div></div>' for i,(k,v) in enumerate(sp))
pts=' '.join(f'{20+i*50},{60-v/fmx*48}' for i,(k,v) in enumerate(fo))
line=f'<svg width="340" height="70"><polyline points="{pts}" fill="none" stroke="#FF3A12" stroke-width="2.5"/>'+''.join(f'<circle cx="{20+i*50}" cy="{60-v/fmx*48}" r="{4 if i==6 else 2.5}" fill="{"#FF3A12" if i==6 else "#fff"}" stroke="#FF3A12" stroke-width="2"/>' for i,(k,v) in enumerate(fo))+f'<text x="320" y="{60-fo[-1][1]/fmx*48-10}" text-anchor="end" font-size="12" font-weight="800" fill="#141416">{fo[-1][1]:,}</text></svg>'
stack=''.join(f'<div style="width:{p}%;background:{c}"></div>' for n,c,v,p,*_ in brands)
mx=max([c[2] for c in cm]+[1]);ctot=sum(c[2] for c in cm)
cmr=''.join(f'<div style="display:flex;align-items:center;margin:7px 0"><span style="width:86px;font-size:12px;font-weight:700">{n}</span><div style="flex:1;background:#EEEDEA;border-radius:4px;height:12px"><div style="width:{max(v/mx*100,2):.0f}%;height:12px;border-radius:4px;background:{c}"></div></div><span style="width:40px;text-align:right;font-size:13px;font-weight:800">{v}</span><span style="width:52px;text-align:right;font-size:11px;color:{"#16A34A" if v>=pv else "#DC2626"}">{"▲" if v>=pv else "▼"}{abs(v-pv)}</span></div>' for n,c,v,pv in cm)
rows=''.join(f'<tr><td><i style="background:{c}"></i><b>{n}</b></td><td class="r"><b>${v:.2f}</b></td><td class="r mu">{p}%</td><td class="r">{pl}</td><td class="r">{f}</td><td class="r">${cpf:.3f}</td></tr>' for n,c,v,p,pl,f,cpf in brands)
LEADS=''.join(f'<tr><td><b>{n}</b><div class="mu">{st}</div></td><td class="r"><b>${v:.2f}</b></td><td class="r"><b>{k}</b>{"" if ch is None else (" "+chip(ch,ch>0))}</td><td class="r">{cpc}</td></tr>' for n,st,v,k,cpc,ch in lead)
LEADCARD=f'<div class="c"><div class="lb">询盘计划（点开官网询价页 / WhatsApp）</div><table><tr><th>计划</th><th>消耗</th><th>点击</th><th>每次点击</th></tr>{LEADS}</table><div class="mu" style="margin-top:6px">点击 = 点开官网询价页或 WhatsApp 的人数；真实询盘数以业务员记录为准</div></div>' if lead else ''
SUMROWS=''.join(f'<tr><td>{E(a)}</td><td class="r"><b>{E(b)}</b></td><td class="r mu">{E(c)}</td></tr>' for a,b,c in summary)
REMIND=(f'<div class="c"><div class="lb">提醒</div><div style="font-size:12px;color:#8C8A90;margin-top:6px;line-height:1.6">昨日消耗为 0 的计划：{"、".join(reminder[:3])}{"" if len(reminder)<=3 else f" 等 {len(reminder)} 个"}</div></div>') if reminder else ''
def _pills(items,c):
    return ''.join(f'<span style="display:inline-block;margin:3px 4px 0 0;padding:2px 7px;border-radius:9px;font-size:11px;background:{c}1F;color:#141416"><b>{E(n)}</b> {p}%</span>' for n,v,p in items)
SRCROWS=''.join(f'<div style="padding:8px 0;border-top:1px solid #F1EFEC"><div style="display:flex;justify-content:space-between;align-items:center"><span style="font-size:13px;font-weight:800"><i style="display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:6px;background:{s["color"]}"></i>{E(s["brand"])}</span><span class="mu">新增关注 {s["follows"]:,} · 6 秒播放 {s["views"]:,}</span></div><div style="margin-top:4px"><span class="mu">粉丝来自</span> {_pills(s["fans"],s["color"]) or "<span class=mu>无</span>"}</div><div style="margin-top:2px"><span class="mu">观众来自</span> {_pills(s["viewers"],"#8C8A90") or "<span class=mu>无</span>"}</div></div>' for s in src)
SRCCARD=f'<div class="c"><div class="lb">粉丝 / 观众来源（昨日广告，按国家）</div>{SRCROWS}<div class="mu" style="margin-top:6px">粉丝 = 广告带来的新增关注；观众 = 6 秒播放；百分比为该品牌昨日占比</div></div>' if src else ''
bal_pct=min(d['days']/14,1)*100
BC='#DC2626' if d['days']<3 else ('#F59E0B' if d['days']<=7 else '#16A34A')
BT=(f'⚠ 余额约 {d["days"]} 天，请尽快充值' if d['days']<3 else f'可用约 {d["days"]} 天')
ADVICE=''.join(f'<div style="display:flex;gap:8px;align-items:flex-start;padding:8px 0;border-top:1px solid #F1EFEC;font-size:12.5px;line-height:1.5"><span style="flex:none;background:{c}1A;color:{c};font-weight:800;font-size:11px;padding:1px 7px;border-radius:9px;margin-top:1px">{t}</span><span>{x}</span></div>' for t,c,x in advice)
NEWS=''.join(f'<div style="padding:9px 0;border-top:1px solid #F1EFEC"><div style="display:flex;align-items:center;gap:6px"><span style="background:{c};color:#fff;font-size:10px;font-weight:800;padding:1px 6px;border-radius:4px">{pf}</span><b style="font-size:13px">{ti}</b></div><div style="font-size:12px;color:#4B4950;margin-top:4px;line-height:1.5">{im}</div><div style="font-size:10px;color:#B5B3B8;margin-top:2px">{src}</div></div>' for pf,c,ti,im,src in news)
h=f'''<html><head><meta charset="utf-8"><style>
body{{margin:0;background:#F6F5F3;font-family:-apple-system,"PingFang SC","Noto Sans CJK SC",Helvetica,Arial;color:#141416}}
.w{{width:390px;padding:12px;box-sizing:border-box}}
.c{{background:#fff;border-radius:14px;padding:14px 16px;margin-top:12px;box-shadow:0 1px 4px rgba(0,0,0,.06)}}
.lb{{font-size:12px;color:#8C8A90;font-weight:600;letter-spacing:.02em}} .mu{{color:#8C8A90;font-size:11px}}
.bn{{font-size:28px;font-weight:800;margin:4px 0 6px;letter-spacing:-.01em}}
.g{{display:grid;grid-template-columns:1fr 1fr;gap:12px}} .g .c{{margin-top:0}} .g{{margin-top:12px}}
.hd{{background:#fff;border-radius:14px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.06)}}
.hd .bar0{{height:6px;background:linear-gradient(90deg,#FF1A0A,#FF8A2A)}}
.hd .in{{padding:14px 16px;display:flex;justify-content:space-between;align-items:center}}
.ti{{font-size:19px;font-weight:800}} .dt{{font-size:12px;color:#8C8A90;margin-top:2px}}
.cols{{display:flex;align-items:flex-end;justify-content:space-between;height:112px;margin-top:6px}}
.col{{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end}}
.bar{{width:26px;border-radius:5px 5px 0 0}} .bv{{font-size:10px;color:#8C8A90;margin-bottom:3px}} .bd{{font-size:10px;color:#8C8A90;margin-top:5px}} .bd.on{{color:#141416;font-weight:800}}
.stk{{display:flex;height:12px;border-radius:6px;overflow:hidden;margin:8px 0 10px}}
table{{width:100%;border-collapse:collapse;font-size:12px}} td{{padding:7px 0;border-top:1px solid #F1EFEC}} td.r{{text-align:right}}
th{{font-size:10px;color:#8C8A90;font-weight:600;text-align:right;padding-bottom:4px}} th:first-child{{text-align:left}}
td i{{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:6px}}
.sum td{{font-size:13px}}
</style></head><body><div class="w">
<div class="hd"><div class="bar0"></div><div class="in"><div><div class="ti">TikTok 广告日报</div><div class="dt">{d["date"]} · {d["wk"]}</div></div><img src="data:image/png;base64,{L}" style="height:26px"></div></div>
<div class="c" style="font-size:15px;font-weight:700;line-height:1.5">昨日新增关注 <span style="color:#FF3A12">{d["fol"]:,}</span>，关注成本 ${d["cpf"]:.3f}</div>
<div class="g">{kpi("昨日消耗",f"${d['spend']:.2f}",gch(d["sp_d"]))}{kpi("新增关注",f"{d['fol']:,}",chip(d["fol_d"],d["fol_d"]>0),True)}{kpi("播放",f"{d['views']}万",chip(d["v_d"],d["v_d"]>0))}{kpi("关注成本",f"${d['cpf']:.3f}",chip(d["c_d"],d["c_d"]<0))}</div>
<div class="c"><div style="display:flex;justify-content:space-between"><span class="lb">账户余额</span><span style="font-size:12px;font-weight:800;color:{BC}">{BT}</span></div>
<div class="bn">${d["bal"]:.2f}</div><div style="background:#EEEDEA;border-radius:6px;height:10px"><div style="width:{bal_pct}%;height:10px;border-radius:6px;background:{BC}"></div></div>
<div style="display:flex;justify-content:space-between" class="mu"><span style="margin-top:4px">0</span><span style="margin-top:4px">7 天</span><span style="margin-top:4px">14 天</span></div></div>
<div class="c"><div class="lb">品牌消耗占比</div><div class="stk">{stack}</div>
<table><tr><th>品牌</th><th>消耗</th><th>占比</th><th>播放</th><th>关注</th><th>关注成本</th></tr>{rows}</table></div>
{LEADCARD}
{SRCCARD}
<div class="c"><div style="display:flex;justify-content:space-between"><span class="lb">各账号评论数（昨日）</span><span style="font-size:12px;font-weight:800">共 {ctot} 条</span></div>{cmr}<div class="mu" style="margin-top:4px">广告带来的评论 · 对比前日</div></div>
<div class="c"><div class="lb">近 7 天消耗（$）</div><div class="cols">{bars}</div></div>
<div class="c"><div class="lb">近 7 天新增关注</div>{line}</div>
<div class="c"><div class="lb">今日调整建议</div>{ADVICE}</div>
<div class="c"><div class="lb">海外社媒精选</div>{NEWS}</div>
{REMIND}<div class="c sum"><div class="lb">汇总</div><table>{SUMROWS}</table></div>
<div style="text-align:center;font-size:10px;color:#B5B3B8;margin:12px 0 4px">数据来源 TikTok for Business · 北京时间</div>
</div></body></html>'''
open('/tmp/brief.html','w').write(h)
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch();pg=b.new_page(viewport={'width':390,'height':800},device_scale_factor=2)
    pg.goto('file:///tmp/brief.html');pg.screenshot(path='/tmp/brief.png',full_page=True);b.close()


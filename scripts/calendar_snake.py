"""Calendar-year contribution snake; only aggregate calendar data is requested."""
import calendar
import datetime as dt
import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont

TZ = ZoneInfo("Asia/Kolkata")
LEVELS = ("NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE")
PALETTES = {
    "light": ("#ebedf0","#9be9a8","#40c463","#30a14e","#216e39"),
    "dark": ("#161b22","#01311f","#034525","#0f6d31","#00c647"),
    "ocean": ("#bfd6f6","#8dbdff","#64a1f4","#4b91f1","#3c7dd9"),
}
X, Y, STEP, CELL = 42, 36, 15, 12
SECONDS = 28
QUERY = """query Calendar($from: DateTime!, $to: DateTime!) {
  viewer {
    login
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar { totalContributions weeks {
        contributionDays { date weekday contributionCount contributionLevel color }
      } }
    }
  }
}"""

def bounds(now):
    if now.tzinfo is None: raise ValueError("Timezone required")
    now = now.astimezone(TZ)
    start = dt.datetime(now.year,1,1,tzinfo=TZ)
    return start, now

def dates(first,last):
    return [first+dt.timedelta(days=i) for i in range((last-first).days+1)]

def fetch(owner, now):
    start,end = bounds(now)
    token=os.environ.get("SNAKE_TOKEN")
    if not token: raise ValueError("Missing SNAKE_TOKEN")
    payload=json.dumps({"query":QUERY,"variables":{"from":start.isoformat(),"to":end.isoformat()}}).encode()
    request=urllib.request.Request("https://api.github.com/graphql",data=payload,headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","User-Agent":"calendar-year-snake"})
    try:
        with urllib.request.urlopen(request,timeout=45) as res:
            result=json.load(res)
    except Exception as exc:
        raise RuntimeError("GitHub GraphQL request failed; check token and service") from None
    if result.get("errors"): raise RuntimeError("GitHub GraphQL returned errors; check token scopes and date range")
    viewer=result["data"]["viewer"]
    if viewer["login"].casefold()!=owner.casefold(): raise ValueError("SNAKE_TOKEN belongs to the wrong account")
    return viewer["contributionsCollection"]["contributionCalendar"]

def grid_position(day,first):
    offset=(first.weekday()+1)%7
    index=offset+(day-first).days
    return index//7,index%7

def validate(source,now):
    start,end=bounds(now)
    first,last=start.date(),end.date()
    expected=set(dates(first,last))
    actual={}
    for week in source["weeks"]:
        for item in week["contributionDays"]:
            day=dt.date.fromisoformat(item["date"])
            # GitHub can include zero-valued padding just outside the requested range.
            if day not in expected:
                if item["contributionCount"]!=0: raise ValueError("Nonzero contribution outside requested date range")
                continue
            if day in actual: raise ValueError("Duplicate date")
            count=item["contributionCount"]; level=item["contributionLevel"]
            if type(count) is not int or count<0 or level not in LEVELS or (count==0)!=(level=="NONE"):
                raise ValueError("Invalid count or intensity")
            if item["weekday"]!=grid_position(day,first)[1]: raise ValueError("Incorrect weekday alignment")
            if not re.fullmatch(r"#[0-9a-fA-F]{6}",item["color"]): raise ValueError("Invalid source color")
            actual[day]=item
    if set(actual)!=expected: raise ValueError("GitHub calendar returned missing dates; refusing to publish")
    if sum(v["contributionCount"] for v in actual.values())!=source["totalContributions"]:
        raise ValueError("Calendar total differs from sum of daily counts")
    return first,last,actual

def layout(first,last,actual):
    final=dt.date(first.year,12,31)
    all_days=dates(first,final)
    cells=[]
    for day in all_days:
        col,row=grid_position(day,first)
        cells.append((day,X+col*STEP,Y+row*STEP,actual.get(day)))
    columns=grid_position(final,first)[0]+1
    # Visit each calendar column in alternating directions, excluding dates
    # outside the year. Include future positions for a smooth full-grid sweep.
    route=sorted(cells,key=lambda c:((c[1]-X)//STEP,c[2] if ((c[1]-X)//STEP)%2==0 else -c[2]))
    return cells,route,X+columns*STEP+15

def timing(route):
    points=[(c[1]+CELL/2,c[2]+CELL/2) for c in route]
    lengths=[0.0]
    for a,b in zip(points,points[1:]): lengths.append(lengths[-1]+math.dist(a,b))
    # Reserve first and last two seconds for a readable intact calendar and reset.
    total=max(lengths[-1],1)
    times=[(2+24*x/total)/SECONDS for x in lengths]
    return points,times

def svg(first,last,actual,theme):
    cells,route,width=layout(first,last,actual)
    points,times=timing(route)
    palette=PALETTES[theme]; fg="#8b949e" if theme=="dark" else "#57606a"
    empty=palette[0]; eat={c[0]:t for c,t in zip(route,times)}
    root=ET.Element("svg",{"xmlns":"http://www.w3.org/2000/svg","width":str(width),"height":"166","viewBox":f"0 0 {width} 166","role":"img","aria-label":f"{first.year} contribution calendar snake"})
    ET.SubElement(root,"title").text=f"{first.year}: {sum(v['contributionCount'] for v in actual.values())} contributions through {last}"
    style=ET.SubElement(root,"style")
    style.text="@media (prefers-reduced-motion: reduce){.snake{display:none}.animated{display:none}.static{display:inline}} @media (prefers-reduced-motion: no-preference){.static{display:none}}"
    for m in range(1,13):
        day=dt.date(first.year,m,1); col,_=grid_position(day,first)
        ET.SubElement(root,"text",{"x":str(X+col*STEP),"y":"24","fill":fg,"font-size":"10","font-family":"sans-serif"}).text=calendar.month_abbr[m]
    for row,label in ((1,"Mon"),(3,"Wed"),(5,"Fri")):
        ET.SubElement(root,"text",{"x":"3","y":str(Y+row*STEP+10),"fill":fg,"font-size":"10","font-family":"sans-serif"}).text=label
    for day,x,y,item in cells:
        level=LEVELS.index(item["contributionLevel"]) if item else 0
        attrs={"x":str(x),"y":str(y),"width":str(CELL),"height":str(CELL),"rx":"2","fill":palette[level],"data-date":day.isoformat()}
        if item:
            attrs.update({"data-count":str(item["contributionCount"]),"data-level":item["contributionLevel"],"data-weekday":str(item["weekday"]),"data-source-color":item["color"]})
        else: attrs["data-future"]="true"
        rect=ET.SubElement(root,"rect",attrs)
        if item:
            ET.SubElement(rect,"title").text=f"{day}: {item['contributionCount']} contributions"
            if level:
                # Overlay the empty square at the time the snake reaches the cell.
                over=ET.SubElement(root,"rect",{"x":str(x),"y":str(y),"width":str(CELL),"height":str(CELL),"rx":"2","fill":empty,"opacity":"0","class":"animated","pointer-events":"none"})
                t=eat[day]
                ET.SubElement(over,"animate",{"attributeName":"opacity","values":"0;0;1;1;0","keyTimes":f"0;{max(0,t-.0001):.6f};{t:.6f};.9999;1","dur":f"{SECONDS}s","repeatCount":"indefinite"})
    # Body segments follow same interpolated path, with small time offsets.
    for i in range(4,-1,-1):
        r=ET.SubElement(root,"rect",{"x":"-5","y":"-5","width":"10","height":"10","rx":"3","fill":"#800080","opacity":str(1-i*.12),"class":"snake"})
        # Match 28 second graph cycle, including start and end pauses.
        values=[points[0]]+points+[points[-1]]
        shift=i*.002
        kt=[0]+[min(t+shift,.999) for t in times]+[1]
        ET.SubElement(r,"animateTransform",{"attributeName":"transform","type":"translate","values":";".join(f"{x:g} {y:g}" for x,y in values),"keyTimes":";".join(f"{t:.6f}" for t in kt),"dur":f"{SECONDS}s","repeatCount":"indefinite","calcMode":"linear"})
    ET.SubElement(root,"text",{"x":str(X),"y":"158","fill":fg,"font-size":"10","font-family":"sans-serif"}).text=f"{first.year} · {sum(v['contributionCount'] for v in actual.values())} contributions"
    return ET.tostring(root,encoding="unicode")

def verify_svg(text,first,last,actual,theme):
    root=ET.fromstring(text)
    rects=[r for r in root.iter() if "data-date" in r.attrib]
    assert len(rects)==(dt.date(first.year,12,31)-first).days+1
    seen=set()
    for r in rects:
        day=dt.date.fromisoformat(r.get("data-date")); assert day not in seen; seen.add(day)
        col,row=grid_position(day,first)
        assert (int(r.get("x")),int(r.get("y")))==(X+col*STEP,Y+row*STEP)
        if day<=last:
            item=actual[day]
            assert r.get("data-count")==str(item["contributionCount"])
            assert r.get("data-level")==item["contributionLevel"]
            assert r.get("data-weekday")==str(item["weekday"])
            assert r.get("data-source-color")==item["color"]
            assert r.get("fill")==PALETTES[theme][LEVELS.index(item["contributionLevel"])]
        else: assert r.get("data-future")=="true" and r.get("data-count") is None

def gif(first,last,actual,path):
    cells,route,width=layout(first,last,actual)
    points,times=timing(route)
    palette=PALETTES["ocean"]
    base=Image.new("RGB",(width,166),"#f5faff")
    draw=ImageDraw.Draw(base)
    for m in range(1,13):
        col,_=grid_position(dt.date(first.year,m,1),first)
        draw.text((X+col*STEP,12),calendar.month_abbr[m],fill="#38516b")
    for row,label in ((1,"Mon"),(3,"Wed"),(5,"Fri")):
        draw.text((3,Y+row*STEP),label,fill="#38516b")
    for day,x,y,item in cells:
        draw.rounded_rectangle((x,y,x+CELL-1,y+CELL-1),radius=2,fill=palette[LEVELS.index(item["contributionLevel"]) if item else 0])
    draw.text((X,145),f"{first.year} | {sum(v['contributionCount'] for v in actual.values())} contributions",fill="#38516b")
    canvas=base.copy(); frames=[base.copy()]
    for i,c in enumerate(route):
        day,x,y,item=c
        if item and item["contributionCount"]:
            ImageDraw.Draw(canvas).rounded_rectangle((x,y,x+CELL-1,y+CELL-1),radius=2,fill=palette[0])
        # GIF uses the same visitation order and theme, with fewer frames.
        if i%2 and i!=len(route)-1: continue
        frame=canvas.copy(); d=ImageDraw.Draw(frame)
        for j in range(max(0,i-4),i+1):
            px,py=points[j]; d.rounded_rectangle((px-5,py-5,px+5,py+5),radius=3,fill="orange")
        frames.append(frame)
    frames.append(base.copy())
    duration=max(20,24000//max(1,len(frames)-2))
    frames[0].save(path,save_all=True,append_images=frames[1:],duration=[2000]+[duration]*(len(frames)-2)+[2000],loop=0,optimize=True,disposal=1)
    with Image.open(path) as result:
        assert result.is_animated and result.size==(width,166)
        frame=result.convert("RGB")
        from PIL import ImageColor
        for day,x,y,item in cells:
            level=LEVELS.index(item["contributionLevel"]) if item else 0
            assert frame.getpixel((x+CELL//2,y+CELL//2))==ImageColor.getrgb(palette[level])

def main():
    owner=os.environ["GITHUB_REPOSITORY_OWNER"]
    now=dt.datetime.now(TZ)
    first,last,actual=validate(fetch(owner,now),now)
    output=Path("dist"); output.mkdir(exist_ok=True)
    for theme,name in (("light","github-snake.svg"),("dark","github-snake-dark.svg")):
        text=svg(first,last,actual,theme)
        verify_svg(text,first,last,actual,theme)
        (output/name).write_text(text,encoding="utf-8")
    gif(first,last,actual,output/"ocean.gif")
    print(f"Verified {len(actual)} daily cells for {first.year}; all three animations generated. No credentials or private repository names logged.")
if __name__=="__main__": main()

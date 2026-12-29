import subprocess, time, re, pathlib, json, xml.etree.ElementTree as ET, sys, math
E=pathlib.Path("evidence"); E.mkdir(exist_ok=True)
PKG="com.blogspot.newapphorizons.fakegps"
ACT=PKG+"/.ui.views.MainActivity"
OBS="qa.aster.probe"
def adb(*args, check=True):
    p=subprocess.run(["adb","-s","emulator-5554",*args],capture_output=True,text=True,timeout=45)
    if check and p.returncode: raise RuntimeError("adb "+str(args[:3])+": "+p.stderr[-400:])
    return p.stdout.strip()
def shell(*args,check=True): return adb("shell",*args,check=check)
def snap(tag):
    for _ in range(3):
        try:
            shell("uiautomator","dump","/sdcard/aster-qa.xml")
            xml=adb("exec-out","cat","/sdcard/aster-qa.xml")
            root=ET.fromstring(xml)
            (E/(tag+".xml")).write_text(xml)
            with (E/(tag+".png")).open("wb") as f: subprocess.run(["adb","-s","emulator-5554","exec-out","screencap","-p"],stdout=f,check=True)
            return root
        except Exception: time.sleep(1)
    raise RuntimeError("UI not available")
def find(root, ids=(), labels=()):
    for n in root.iter("node"):
        rid=n.get("resource-id","").split("/")[-1]
        txt=n.get("text","").strip().lower()
        desc=n.get("content-desc","").strip().lower()
        if n.get("enabled")=="true" and (rid in ids or txt in labels or desc in labels):
            return n
def tap(n):
    a,b,c,d=map(int,re.findall(r"\d+",n.get("bounds","")))
    assert c>a and d>b
    shell("input","tap",str((a+c)//2),str((b+d)//2))
def dismiss_setup(tag):
    # Local disposable app only. No account or external service sign-in.
    for i in range(12):
        rt=snap(tag+"-setup-"+str(i))
        if find(rt,ids=("activity_main_fab",)) is not None: return True
        n=find(rt,ids=("permission_allow_foreground_only_button","permission_allow_button","permission_allow_one_time_button"),
            labels=("accept","i agree","agree","while using the app","allow","got it","continue","ok","not now"))
        if n is None: time.sleep(2)
        else: tap(n); time.sleep(2)
    return False
def observe(phase):
    shell("am","force-stop",OBS)
    shell("am","start","-W","-n",OBS+"/.LocationProbe","--es","phase",phase)
    if not phase.endswith("-active"):
        adb("emu","geo","fix","-25.0","0.5")
    time.sleep(10)
    (E/(phase+"-location.txt")).write_text(shell("dumpsys","location"))
    lines=adb("logcat","-d","-s","ASTER_QA:I","*:S")
    lines=[line for line in lines.splitlines() if " "+phase+" " in line]
    (E/(phase+"-observer.log")).write_text("\n".join(lines)+"\n")
    print("\n".join(lines),flush=True)
    return {"local_http":any("HTTP status=200 expectedPayload=true" in s for s in lines),
            "https":any("HTTPS status=200" in s for s in lines),
            "mock":any(" mock=true " in s for s in lines),
            "location_seen":any(" lat=" in s for s in lines),
            "final_gps":next(({"mock":m.group(1)=="true","lat":float(m.group(2)),"lon":float(m.group(3))} for s in reversed(lines) if (m:=re.search(r"final-gps provider=gps mock=(true|false) lat=([-0-9.]+) lon=([-0-9.]+)",s))),None),
            "final_fused_mock":next((m.group(1)=="true" for s in reversed(lines) if (m:=re.search(r"final-fused provider=fused mock=(true|false)",s))),None)}
def launch(): shell("am","start","-W","-n",ACT); time.sleep(5)
def service(tag):
    result=shell("dumpsys","activity","services",PKG)
    (E/(tag+"-service.txt")).write_text(result)
    return "FakeGPSServiceV2" in result and "ServiceRecord" in result
def click_fab(tag):
    root=snap(tag)
    n=find(root,ids=("activity_main_fab",))
    if n is None: return False
    tap(n); return True
def replace_input(node,value):
    tap(node)
    old=node.get("text","")
    try:
        float(old)
        shell("input","keyevent","123")
        for _ in range(len(old)):shell("input","keyevent","67")
    except ValueError:pass
    shell("input","text",str(value))
def choose_coordinate(tag,lat,lon):
    root=snap(tag+"-search-start")
    button=find(root,ids=("action_search",),labels=("search",))
    if button is None:
        overflow=find(root,labels=("more options",))
        if overflow is not None:
            tap(overflow); time.sleep(1); root=snap(tag+"-overflow")
            button=find(root,ids=("action_search",),labels=("search",))
    if button is None: return {"submitted":False,"reason":"search button missing"}
    tap(button);time.sleep(2)
    root=snap(tag+"-search-dialog")
    latnode=find(root,ids=("insert_coordinate_latitude",)); lonnode=find(root,ids=("insert_coordinate_longitude",))
    if latnode is None or lonnode is None:
        n=find(root,labels=("coordinates",))
        if n is not None: tap(n);time.sleep(1)
        root=snap(tag+"-coord-tab")
        latnode=find(root,ids=("insert_coordinate_latitude",)); lonnode=find(root,ids=("insert_coordinate_longitude",))
    if latnode is None or lonnode is None: return {"submitted":False,"reason":"coordinate fields missing"}
    replace_input(latnode,lat);time.sleep(1)
    root=snap(tag+"-latitude-entered")
    lonnode=find(root,ids=("insert_coordinate_longitude",))
    if lonnode is None: return {"submitted":False,"reason":"longitude field missing"}
    replace_input(lonnode,lon);time.sleep(1)
    root=snap(tag+"-longitude-entered")
    entered=[find(root,ids=(i,)) for i in ("insert_coordinate_latitude","insert_coordinate_longitude")]
    try: match=all(n is not None for n in entered) and abs(float(entered[0].get("text"))-lat)<1e-7 and abs(float(entered[1].get("text"))-lon)<1e-7
    except Exception: match=False
    if not match: return {"submitted":False,"reason":"visible coordinate values did not match"}
    ok=find(root,ids=("button1",),labels=("ok",))
    if ok is None:
        shell("input","keyevent","4");time.sleep(1);root=snap(tag+"-hide-keyboard")
        ok=find(root,ids=("button1",),labels=("ok",))
    if ok is None:return {"submitted":False,"reason":"confirmation missing"}
    tap(ok);time.sleep(4)
    return {"submitted":True,"requested_lat":lat,"requested_lon":lon}

summary={}
assert shell("getprop","ro.kernel.qemu")=="1"
def identity():
    package=shell("dumpsys","package",PKG)
    first=re.search(r"firstInstallTime=([^\n]+)",package)
    uid=re.search(r"uid:(\d+)",shell("pm","list","packages","-U",PKG))
    return {"first":first.group(1).strip() if first else None,"uid":uid.group(1) if uid else None}
try:
    summary["old_install"]=adb("install","-g","previous-v2.apk",check=False)
    assert "Success" in summary["old_install"]
    shell("settings","put","global","development_settings_enabled","1")
    shell("appops","set",PKG,"android:mock_location","allow")
    launch()
    summary["prior_ui_ready"]=dismiss_setup("prior")
    assert summary["prior_ui_ready"]
    before=identity()
    shell("am","force-stop",PKG)
    time.sleep(3)
    summary["update"]=adb("install","-r","candidate-v3.apk",check=False)
    after=identity()
    summary["same_first_install_timestamp"]=bool(before["first"] and before["first"]==after["first"])
    summary["same_uid"]=bool(before["uid"] and before["uid"]==after["uid"])
    shell("am","start","-W","-n",PKG+"/aster.les.LesWelcomeActivity");time.sleep(5)
    rt=snap("after-v3-update-initial")
    labels=[n.get("text","").lower() for n in rt.iter("node")]
    summary["new_dashboard_without_onboarding"]=("bookmarks" in labels or "북마크" in labels) and not any(x in ("welcome","환영합니다","choose your language","언어 선택") for x in labels)
    if not summary["new_dashboard_without_onboarding"]:print("UPDATE_UI_LABELS",[x[:35] for x in labels if x][:20],flush=True)
    assert "Success" in summary["update"] and summary["same_first_install_timestamp"] and summary["same_uid"] and summary["new_dashboard_without_onboarding"]
    print("LES3_OVERINSTALL_AND_SETUP_RETENTION_PASS")
finally:
    (E/"v3-upgrade-summary.json").write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2),flush=True)
    shell("am","force-stop",PKG,check=False)
    adb("uninstall",PKG,check=False)

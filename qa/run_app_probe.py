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
shell("settings","put","global","development_settings_enabled","1")
shell("cmd","location","set-location-enabled","true",check=False)
adb("install","-g","probe.apk")
for variant,file in [("candidate","AsTeR_Ai_Les_OSM_beta.apk")]:
    record={}; summary[variant]=record
    try:
        prior=adb("install","-g","previous-beta.apk",check=False);record["prior_install"]=prior
        prior_package=shell("dumpsys","package",PKG)
        prior_first=re.search(r"firstInstallTime=([^\n]+)",prior_package)
        prior_uid=re.search(r"uid:(\d+)",shell("pm","list","packages","-U",PKG))
        result=adb("install","-r","-g",file,check=False);record["install"]=result;print(variant,result,flush=True)
        current_package=shell("dumpsys","package",PKG)
        current_first=re.search(r"firstInstallTime=([^\n]+)",current_package)
        current_uid=re.search(r"uid:(\d+)",shell("pm","list","packages","-U",PKG))
        record["same_signer_upgrade"]=bool("Success" in prior and "Success" in result and prior_first and current_first and prior_first.group(1)==current_first.group(1) and prior_uid and current_uid and prior_uid.group(1)==current_uid.group(1))
        if "Success" not in result: continue
        shell("appops","set",PKG,"android:mock_location","allow")
        shell("appops","get",PKG,"android:mock_location")
        # A synthetic emulator baseline in the ocean; no user location.
        adb("emu","geo","fix","-25.0","0.5")
        time.sleep(3)
        for attempt in range(3):
            phase=variant+"-before"+("-retry"+str(attempt) if attempt else "")
            record["before"]=observe(phase)
            if record["before"]["local_http"] and record["before"]["location_seen"] and not record["before"]["mock"]: break
        record["baseline_ready"]=record["before"]["local_http"] and record["before"]["location_seen"] and not record["before"]["mock"]
        launch()
        record["ui_ready"]=dismiss_setup(variant)
        if not record["ui_ready"]:
            root=snap(variant+"-setup-final")
            record["visible_resource_ids"]=sorted(set(n.get("resource-id","").split("/")[-1] for n in root.iter("node") if n.get("resource-id")))
            continue
        # A public landmark coordinate, chosen through the app's own coordinate dialog.
        # No location service receives user data.
        record["coordinate_selection"]=choose_coordinate(variant,37.5665,126.978)
        if not record["coordinate_selection"]["submitted"]:
            continue
        record["start_tapped"]=click_fab(variant+"-start-ui")
        time.sleep(8)
        snap(variant+"-after-start")
        record["active_service"]=service(variant+"-active")
        record["active"]=observe(variant+"-active")
        actual=record["active"].get("final_gps") or {}
        record["coordinate_match"]=bool(actual.get("mock") and abs(actual.get("lat",999)-37.5665)<0.01 and abs(actual.get("lon",999)-126.978)<0.01)
        launch()
        record["stop_tapped"]=click_fab(variant+"-stop-ui") if record["active_service"] else False
        time.sleep(6)
        record["service_after_stop"]=service(variant+"-stopped")
        # Re-feed ordinary emulator GPS to see if normal state returns.
        adb("emu","geo","fix","-25.0","0.5")
        record["after"]=observe(variant+"-after")
        # Re-select a distinctly different public landmark after explicit stop.
        launch()
        record["second_selection"]=choose_coordinate(variant+"-second",35.1796,129.0756)
        if record["second_selection"]["submitted"]:
            record["second_start"]=click_fab(variant+"-second-start")
            time.sleep(8)
            record["second_service"]=service(variant+"-second-active")
            record["second_active"]=observe(variant+"-second-active")
            actual2=record["second_active"].get("final_gps") or {}
            record["second_coordinate_match"]=bool(actual2.get("mock") and abs(actual2.get("lat",999)-35.1796)<0.01 and abs(actual2.get("lon",999)-129.0756)<0.01)
            launch()
            record["second_stop"]=click_fab(variant+"-second-stop") if record["second_service"] else False
            time.sleep(6)
            record["second_service_after_stop"]=service(variant+"-second-stopped")
            record["second_after"]=observe(variant+"-second-after")
        (E/(variant+"-crash.txt")).write_text(adb("logcat","-d","-b","crash"))
    except Exception as e:
        record["error"]=str(e)
    finally:
        if variant == "candidate":
            # Synthetic fixture only; summarize recognized markers, no raw private app logs.
            raw=adb("logcat","-d","-s","ASTER_MAP:D","*:S",check=False)
            record["map_diagnostic_count"]=sum("ASTER_MAP" in line for line in raw.splitlines())
            pattern=r"ASTER_MAP\s*:\s*(coordinate event bridge registered|coordinate event bridge unavailable: [A-Za-z]+|explicit coordinate accepted|start-stop control connected|original mock service stop requested|selected-coordinate original service start requested|start-stop failed: [A-Za-z]+|map tile decoded)"
            matches=[m.group(1) for line in raw.splitlines() if (m:=re.search(pattern,line))]
            record["map_diagnostics"]={msg:matches.count(msg) for msg in sorted(set(matches))}
        shell("am","force-stop",PKG,check=False)
        adb("uninstall",PKG,check=False)
        shell("am","force-stop",OBS,check=False)
        (E/"summary.json").write_text(json.dumps(summary,indent=2))
print(json.dumps(summary,indent=2),flush=True)
# The isolated pass criterion is deliberately independent of third-party services.
c=summary.get("candidate",{})
if not (c.get("same_signer_upgrade") and c.get("second_coordinate_match") and c.get("second_service") and c.get("second_stop") and c.get("second_service_after_stop") is False and c.get("second_active",{}).get("local_http") and c.get("second_active",{}).get("https") and (c.get("second_after",{}).get("final_gps") or {}).get("mock") is False and c.get("second_after",{}).get("final_fused_mock") is False and c.get("baseline_ready") and c.get("coordinate_match") and c.get("active_service") and c.get("active",{}).get("mock") and c.get("before",{}).get("local_http") and c.get("active",{}).get("local_http") and c.get("after",{}).get("local_http") and all(c.get(phase,{}).get("https") for phase in ("before","active","after")) and c.get("stop_tapped") and c.get("service_after_stop") is False and (c.get("after",{}).get("final_gps") or {}).get("mock") is False and c.get("after",{}).get("final_fused_mock") is False):
    sys.exit("CANDIDATE_UI_OR_NETWORK_OR_LOCATION_NOT_VERIFIED")
print("CANDIDATE_ISOLATED_MOCK_LOCATION_AND_NETWORK_PASS")

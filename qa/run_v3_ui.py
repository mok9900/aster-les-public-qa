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
    button=find(root,ids=("action_search",),labels=("search","검색"))
    if button is None:
        overflow=find(root,labels=("more options","추가 옵션"))
        if overflow is not None:
            tap(overflow); time.sleep(1); root=snap(tag+"-overflow")
            button=find(root,ids=("action_search",),labels=("search",))
    if button is None: return {"submitted":False,"reason":"search button missing"}
    tap(button);time.sleep(2)
    root=snap(tag+"-search-dialog")
    latnode=find(root,ids=("insert_coordinate_latitude",)); lonnode=find(root,ids=("insert_coordinate_longitude",))
    if latnode is None or lonnode is None:
        n=find(root,labels=("coordinates","좌표"))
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
    ok=find(root,ids=("button1",),labels=("ok","확인"))
    if ok is None:
        shell("input","keyevent","4");time.sleep(1);root=snap(tag+"-hide-keyboard")
        ok=find(root,ids=("button1",),labels=("ok","확인"))
    if ok is None:return {"submitted":False,"reason":"confirmation missing"}
    tap(ok);time.sleep(4)
    return {"submitted":True,"requested_lat":lat,"requested_lon":lon}

WELCOME=PKG+"/aster.les.LesWelcomeActivity"
state={}
def log(flag,value=True):
    state[flag]=bool(value);print("QA",flag,state[flag],flush=True)
def textnodes(rt):
    return [n for n in rt.iter("node") if n.get("enabled")=="true"]
def match(rt,labels=(),ids=(),partial=False):
    for n in textnodes(rt):
        rid=n.get("resource-id","").split("/")[-1]
        vals=[n.get("text",""),n.get("content-desc","")]
        if rid in ids or any((any(x.lower() in v.lower() for x in labels) if partial else v.lower() in [x.lower() for x in labels]) for v in vals if v):return n
    return None
def wait_node(tag,labels=(),ids=(),partial=False,tries=7):
    for i in range(tries):
        rt=snap(tag+str(i));n=match(rt,labels,ids,partial)
        if n is not None:return n
        time.sleep(1)
    # Synthetic emulator only, identify short UI state for reproducible failure.
    print("MISSING",tag,[(n.get("resource-id","").split("/")[-1],n.get("text","")[:50]) for n in textnodes(rt) if n.get("text") or n.get("resource-id")][:25],flush=True)
    raise RuntimeError("Missing expected UI: "+tag)
def choose(tag,labels=(),ids=(),partial=False,tries=7):
    tap(wait_node(tag,labels,ids,partial,tries));time.sleep(1.4)
def back():shell("input","keyevent","4");time.sleep(1)
def open_launcher():shell("am","start","-W","-n",WELCOME);time.sleep(3)
def clean_main():
    for i in range(10):
        rt=snap("initial-original-"+str(i))
        n=match(rt,("동의","accept","i agree","while using the app","allow","허용","사용 중에만 허용","got it","ok","확인"),("permission_allow_foreground_only_button","permission_allow_button"))
        if n is not None:tap(n);time.sleep(2);continue
        if match(rt,("북마크","Bookmarks"),partial=False) is not None:return
        time.sleep(1)
    raise RuntimeError("Map UI not ready")
def mode_counts():
    lines=adb("logcat","-d","-s","ASTER_MAP:D","*:S",check=False)
    return {k:sum(("map tile decoded "+k) in s for s in lines.splitlines()) for k in ("osm","sat","labels")}
def select_mode(mode,label,marker):
    choose("open-"+mode,("일반","위성","하이브리드"),partial=False)
    choose("pick-"+mode,(label,),partial=True)
    wait_node("shown-"+mode,(mode,),partial=False)
    for _ in range(12):
        if mode_counts().get(marker,0)>0:return True
        time.sleep(3)
    return False
def assert_app_not_running(tag):
    if service(tag):raise RuntimeError("Unexpected mock service")
def checkstep(key,func):
    try:log(key,func())
    except Exception as ex:
        state[key]=False;state[key+"_error"]=str(ex);print("STEP_FAILED",key,str(ex),flush=True)
        try:back()
        except Exception:pass

assert shell("getprop","ro.kernel.qemu")=="1"
try:
    shell("settings","put","global","development_settings_enabled","1")
    shell("cmd","location","set-location-enabled","true",check=False)
    adb("install","-g","probe.apk")
    result=adb("install","candidate-v3.apk",check=False);state["fresh_install"]="Success" in result;assert state["fresh_install"]
    shell("appops","set",PKG,"android:mock_location","allow")
    adb("emu","geo","fix","126.978","37.5665")
    open_launcher()
    wait_node("welcome",("Welcome","환영합니다"));log("first_welcome")
    choose("welcome-next",("Next","다음"))
    wait_node("language-title",("Choose your language","언어 선택"));log("language_picker")
    choose("choose-ko",("한국어 · Korean",),partial=True)
    choose("ko-next",("다음",))
    wait_node("developer-step",("개발자 옵션 설정",));log("korean_selection_applied")
    choose("dev-open",("개발자 옵션 열기",))
    time.sleep(5)
    rt=snap("android-dev-options")
    log("developer_settings_opened",any("com.android.settings" in n.get("package","") for n in rt.iter("node")))
    back()
    choose("check-dev",("확인 후 다음",))
    wait_node("permission-step",("위치 권한",));log("location_permission_step")
    # Fresh install with no -g: the actual permission request must occur in the system dialog.
    rt=snap("location-permission-state")
    n=match(rt,("위치 권한 허용",))
    if n is not None:
        tap(n)
        choose("android-location-permission",ids=("permission_allow_foreground_only_button","permission_allow_button","permission_allow_one_time_button"))
        log("permission_dialog_accepted")
    else:log("permission_dialog_accepted",False)
    for i in range(6):
        rt=snap("finish-wizard"+str(i));n=match(rt,("시작하기",))
        if n is not None:tap(n);log("final_welcome");break
        n=match(rt,("다음",))
        if n is not None:tap(n)
        time.sleep(2)
    assert state.get("final_welcome")
    time.sleep(3);clean_main()
    wait_node("main-bookmarks",("북마크",));log("main_ready")
    assert_app_not_running("before-location")
    adb("emu","geo","fix","126.978","37.5665");time.sleep(10)
    rt=snap("location-readback")
    log("device_location_display",match(rt,("현재 기기 위치","마지막 비모의 위치"),partial=True) is not None)
    choose("current-location",("내 위치",))
    time.sleep(5)
    choose("direct-coordinates",("좌표",))
    wait_node("direct-dialog-title",("좌표 입력",))
    rt=snap("direct-coordinate-fields")
    fields=[n for n in rt.iter("node") if n.get("class")=="android.widget.EditText"]
    assert len(fields)==2,"coordinate dialog did not expose two fields"
    replace_input(fields[0],37.5665);time.sleep(1)
    rt=snap("direct-lat-entered");fields=[n for n in rt.iter("node") if n.get("class")=="android.widget.EditText"]
    replace_input(fields[1],126.978);time.sleep(1)
    rt=snap("direct-lon-entered");fields=[n for n in rt.iter("node") if n.get("class")=="android.widget.EditText"]
    assert abs(float(fields[0].get("text"))-37.5665)<.000001 and abs(float(fields[1].get("text"))-126.978)<.000001
    choose("direct-confirm",("지도에서 선택",))
    log("direct_coordinate_selected")
    # Verify actual map layer data, not just selected labels.
    log("street_decoded",mode_counts()["osm"]>0)
    checkstep("satellite_tiles",lambda: select_mode("위성","위성 · Sentinel-2","sat"))
    checkstep("hybrid_tiles",lambda:select_mode("하이브리드","하이브리드 · 위성","labels"))
    state["tile_counts"]=mode_counts()
    # Persist a bookmark and select again via its own list.
    def bookmark():
        choose("bookmarks",("북마크",))
        choose("save-bookmark",("선택한 위치 저장",),partial=True)
        choose("bookmark-name-ok",("확인",),("button1",))
        choose("bookmark-row",("위치 1",),partial=True)
        choose("bookmark-select",("지도에서 선택",))
        return True
    checkstep("bookmark_roundtrip",bookmark)
    def routine():
        choose("routines",("예약 루틴",))
        choose("new-routine",("새 위치 루틴",),partial=True)
        choose("routine-name-ok",("확인",),("button1",))
        choose("routine-repeat-daily",("매일",))
        choose("time-ok",("확인","OK"),("button1",))
        choose("schedule-save",("저장",))
        wait_node("routine-row",("내 루틴",),partial=True)
        log("os_alarm_registered","aster.les.action.LOCATION_ROUTINE" in shell("dumpsys","alarm"))
        back()
        assert_app_not_running("routine-did-not-auto-activate")
        return True
    checkstep("routine_saved",routine)
    # Prove the original service still uses the selected coordinate, and the OS mock flags remain intact.
    launch();state["start_tapped"]=click_fab("v3-start")
    time.sleep(8)
    log("active_service",service("v3-active"))
    state["active"]=observe("v3-active")
    a=state["active"].get("final_gps") or {}
    log("gps_coordinate_match",bool(a.get("mock") and abs(a.get("lat",999)-37.5665)<.01 and abs(a.get("lon",999)-126.978)<.01))
    launch();state["stop_tapped"]=click_fab("v3-stop")
    time.sleep(6);log("service_stopped",not service("v3-stop-check"))
    state["after"]=observe("v3-after")
    log("normal_location_restored",(state["after"].get("final_gps") or {}).get("mock") is False and state["after"].get("final_fused_mock") is False)
    log("network_active_and_stopped", all(state[p].get("local_http") and state[p].get("https") for p in ("active","after")))
    # A new launch must not require onboarding again.
    shell("am","force-stop",PKG);open_launcher()
    wait_node("relaunch-dashboard",("북마크",));log("first_setup_retained")
    choose("relaunch-bookmarks",("북마크",));wait_node("bookmark-persisted",("위치 1",),partial=True);log("bookmark_persisted");back()
    choose("relaunch-routines",("예약 루틴",));wait_node("routine-persisted",("내 루틴",),partial=True);log("routine_persisted")
    choose("routine-row-disable",("내 루틴",),partial=True);choose("disable-routine",("예약 중지",))
    wait_node("routine-disabled",("중지됨",),partial=True);log("routine_disabled");back()
    choose("les-settings",("설정",))
    choose("english-setting",("앱 언어",),partial=True)
    choose("switch-english",("English",))
    wait_node("english-display",("Bookmarks",));log("english_ui")
except Exception as ex:
    state["failure"]=str(ex);print("V3_TEST_ERROR",str(ex),flush=True)
finally:
    (E/"v3-summary.json").write_text(json.dumps(state,ensure_ascii=False,indent=2))
    print(json.dumps(state,ensure_ascii=False,indent=2),flush=True)
    shell("am","force-stop",PKG,check=False)
    adb("uninstall",PKG,check=False)
required=("fresh_install","first_welcome","language_picker","korean_selection_applied","developer_settings_opened","location_permission_step","permission_dialog_accepted","final_welcome","main_ready","device_location_display","direct_coordinate_selected","street_decoded","satellite_tiles","hybrid_tiles","bookmark_roundtrip","routine_saved","os_alarm_registered","gps_coordinate_match","service_stopped","normal_location_restored","network_active_and_stopped","first_setup_retained","bookmark_persisted","routine_persisted","routine_disabled","english_ui")
if not all(state.get(k) is True for k in required):
    sys.exit("V3_REQUIRED_CHECKS_NOT_VERIFIED: "+", ".join(k for k in required if state.get(k) is not True))
print("ASTER_LES_V3_ANDROID_UI_PASS")

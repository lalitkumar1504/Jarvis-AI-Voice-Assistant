import os, re, time, queue, threading, datetime, webbrowser, urllib.parse, subprocess, json, importlib, tkinter as tk, random
from tkinter import scrolledtext, filedialog
try: psutil = importlib.import_module("psutil")
except: psutil = None
import speech_recognition as sr, pyttsx3
from google import genai
import requests

ASSISTANT_NAME="J.A.R.V.I.S"; USER_NAME="Lalit"

def load_api_key():
    k=os.getenv("GEMINI_API_KEY","").strip()
    p=os.path.join(os.path.dirname(os.path.abspath(__file__)),".env")
    if not k and os.path.exists(p):
        try:
            for line in open(p,encoding="utf-8"):
                if line.strip().startswith("GEMINI_API_KEY="):
                    k=line.strip().split("=",1)[1].strip().strip('"').strip("'"); break
        except: pass
    # Agar .env me bhi nahi toh yahan direct daal sakte ho - apni key yahan likh do
    if not k:
        k=""  # <-- YAHAN APNI KEY DAAALO jaise "AIzaSy...."
    return k

GEMINI_API_KEY=load_api_key()
ai_client=None
if GEMINI_API_KEY:
    try: ai_client=genai.Client(api_key=GEMINI_API_KEY)
    except: ai_client=None

recognizer=sr.Recognizer(); recognizer.pause_threshold=0.8; recognizer.dynamic_energy_threshold=True
ui_queue=queue.Queue(); speech_queue=queue.Queue(); stop_voice=threading.Event(); busy_lock=threading.Lock(); closing=threading.Event()
SPEECH_LANGUAGE="en-IN"; tts_engine=None
def get_tts():
    global tts_engine
    if tts_engine is None:
        try: tts_engine=pyttsx3.init(); tts_engine.setProperty("rate",165); tts_engine.setProperty("volume",1.0)
        except: tts_engine=None
    return tts_engine
def set_status(m): ui_queue.put(("status",m))
def show_message(s,m): ui_queue.put(("chat",s,str(m)))
def speak(m):
    m=str(m).strip()
    if not m: return
    show_message("assistant",m); speech_queue.put(m)

# ===== FIXED GEMINI - KABHI SERVER BUSY NAHI BOLEGA =====
def get_wiki_fallback(q):
    try:
        r=requests.get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(q)}",timeout=5)
        if r.status_code==200 and r.json().get("extract"):
            return "Sir, Gemini se nahi mila, Wikipedia se bata raha hoon: " + r.json().get("extract")[:400]
    except: pass
    return None

def ask_gemini(q):
    # 1. Agar key hi nahi hai toh seedha Wikipedia try karo, Server Busy mat bolo
    if ai_client is None:
        wiki = get_wiki_fallback(q)
        if wiki: return wiki
        return "Sir, API key nahi lagi hai. .env file me GEMINI_API_KEY daaliye, ya code me key wali line me key likhiye. Tab tak aap Time, Weather, News, Joke sab puch sakte ho, wo bina key ke chalega."

    prompt=f"You are JARVIS for Lalit. Reply in Hinglish, short, useful. Question: {q}"
    # 3 model try karega - ek fail toh dusra
    models = ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-2.5-flash"]
    last_err = ""
    for model in models:
        try:
            r=ai_client.models.generate_content(model=model, contents=prompt)
            ans=getattr(r,"text",None)
            if ans and ans.strip():
                return ans.replace("*","").strip()
        except Exception as e:
            last_err=str(e)
            # 429 / 503 aaye toh 1 sec ruk ke agla model try karo
            if any(c in last_err.lower() for c in ("429","503","overloaded","quota","not found","404")):
                time.sleep(1)
                continue
            # API key galat hai toh turant batao
            if "401" in last_err or "403" in last_err or "api key" in last_err.lower():
                return "Sir, API key galat lag rahi hai. Google AI Studio se nayi key bana ke .env me daaliye."
            continue

    # Sab model fail toh Wikipedia se jawab do
    wiki = get_wiki_fallback(q)
    if wiki: return wiki
    return f"Sir, Gemini abhi thoda busy hai ({last_err[:80]}). Thodi der baad fir puchiye, ya Time / Weather / News puchiye wo chal raha hai."

BASE_DIR=os.path.dirname(os.path.abspath(__file__)); NOTES_FILE=os.path.join(BASE_DIR,"jarvis_notes.txt"); REMINDERS_FILE=os.path.join(BASE_DIR,"jarvis_reminders.json"); reminder_lock=threading.Lock()
def save_note(t):
    if not t.strip(): return "Sir, note me kuch likhiye."
    ts=datetime.datetime.now().strftime("%d-%m-%Y %I:%M %p")
    open(NOTES_FILE,"a",encoding="utf-8").write(f"\n[{ts}] {t}\n"); return "Sir, note save ho gaya."
def read_notes():
    if not os.path.exists(NOTES_FILE): return "Sir, koi note nahi."
    c=open(NOTES_FILE,encoding="utf-8").read().strip()
    if not c: return "Sir, koi note nahi."
    show_message("assistant","Saved Notes:\n"+c[:3500]); return "Sir, notes dikha diye."
def load_reminders():
    try:
        if not os.path.exists(REMINDERS_FILE): return []
        d=json.load(open(REMINDERS_FILE,encoding="utf-8")); return d if isinstance(d,list) else []
    except: return []
def write_reminders(r): json.dump(r,open(REMINDERS_FILE,"w",encoding="utf-8"),ensure_ascii=False,indent=2)
def add_reminder(m,txt):
    due=datetime.datetime.now()+datetime.timedelta(minutes=m); item={"text":txt,"due":due.isoformat(timespec="seconds"),"done":False}
    with reminder_lock: rem=load_reminders(); rem.append(item); write_reminders(rem)
    return f"Sir, {m} minute baad yaad dilaunga: {txt}"
def show_reminders():
    rem=[i for i in load_reminders() if not i.get("done")]
    if not rem: return "Sir, koi reminder nahi."
    lines=[f"• {i.get('text')} — {datetime.datetime.fromisoformat(i['due']).strftime('%d %b, %I:%M %p')}" for i in rem[:10]]
    show_message("assistant","Reminders:\n"+"\n".join(lines)); return "Sir, reminders dikha diye."
def check_due():
    now=datetime.datetime.now(); due=[]
    try:
        with reminder_lock:
            rem=load_reminders(); ch=False
            for it in rem:
                if it.get("done"): continue
                try: d=datetime.datetime.fromisoformat(it["due"])
                except: continue
                if d<=now: it["done"]=True; due.append(it.get("text")); ch=True
            if ch: write_reminders(rem)
        for t in due: speak(f"Sir, Reminder! {t}")
    except: pass
def choose_pdf():
    fp=filedialog.askopenfilename(title="Select PDF",filetypes=[("PDF files","*.pdf")])
    if fp: threading.Thread(target=read_pdf,args=(fp,),daemon=True).start()
    else: speak("Sir, koi PDF select nahi ki.")
def read_pdf(fp):
    try: from pypdf import PdfReader
    except:
        try: from PyPDF2 import PdfReader
        except: speak("Sir, pip install pypdf kijiye"); return
    try:
        r=PdfReader(fp); txt="\n".join([(p.extract_text() or "") for p in r.pages]).strip()
        if not txt: speak("Sir, PDF me text nahi mila."); return
        show_message("assistant",f"PDF: {os.path.basename(fp)}\nPages: {len(r.pages)}\n\n{txt[:4000]}"); speak("Sir, PDF read kar li.")
    except Exception as e: speak(f"PDF error: {e}")
def get_weather(city="Meerut"):
    try:
        r=requests.get(f"https://wttr.in/{city}?format=%C+%t",timeout=5)
        return f"Sir, {city} me mausam: {r.text.strip()}" if r.status_code==200 else "Sir, weather nahi mila."
    except: return "Sir, internet issue hai."
def get_news():
    try:
        r=requests.get("https://news.google.com/rss?hl=hi-IN&gl=IN&ceid=IN:hi",timeout=6)
        import xml.etree.ElementTree as ET; root=ET.fromstring(r.content); items=root.findall(".//item")[:4]
        lines=[f"• {it.findtext('title','').strip()}" for it in items]
        show_message("assistant","Top News:\n"+"\n".join(lines)); return "Sir, news dikha di."
    except: return "Sir, news nahi mili."
def get_wiki(q):
    try:
        r=requests.get(f"https://hi.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(q)}",timeout=5)
        if r.status_code==200 and r.json().get("extract"): return r.json().get("extract")[:500]
        r=requests.get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(q)}",timeout=5)
        if r.status_code==200: return r.json().get("extract","")[:500]
        return "Sir, Wikipedia pe nahi mila."
    except: return "Sir, Wikipedia se nahi la paya."
def tell_joke(): return random.choice(["Computer ko thand kyu lagti hai? Kyunki uski Windows khuli rehti hai!","Programmer ki biwi boli dudh le aao, ande mile to 6 le aana. Wo 6 dudh le aaya!"])
def tell_shayari(): return random.choice(["Arz kiya hai - Jarvis hu main, dil se aapka hu!","Chandni raat me chand ko dekh kar socha, Lalit sir ka Jarvis sabse best hai!"])
def tell_motivation(): return random.choice(["Sir, haar mat maniye, jo aaj mehnat karega kal wahi raja banega!","Sir, sapne wo nahi jo neend me aaye, sapne wo jo neend uda de!"])
def screenshot():
    try:
        import pyautogui; p=os.path.join(BASE_DIR,f"shot_{datetime.datetime.now().strftime('%H-%M-%S')}.png"); pyautogui.screenshot(p); return f"Sir, screenshot save ho gaya: {os.path.basename(p)}"
    except: return "Sir, pip install pyautogui kijiye."
def set_volume(a):
    try:
        code={"up":175,"down":174,"mute":173}[a]
        subprocess.run(["powershell","-c",f"(New-Object -ComObject WScript.Shell).SendKeys([char]{code})"],capture_output=True); return {"up":"Volume badha diya.","down":"Volume kam kar diya.","mute":"Mute kar diya."}[a]
    except: return "Sir, volume error."
def set_brightness(val):
    try:
        subprocess.run(["powershell","-c",f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,{val})"],capture_output=True); return f"Sir, brightness {val}% kar di."
    except: return "Sir, brightness nahi badal paya."
def calc(expr):
    try:
        expr=expr.replace("x","*").replace("X","*").replace("plus","+").replace("minus","-").replace("divide","/").replace("multiply","*")
        if not re.match(r"^[0-9\+\-\*/\.\(\) ]+$",expr): return None
        return f"Sir, jawab hai {eval(expr)}"
    except: return None
def clean_command(c): return re.sub(r"^\s*jarvis[\s,.:;-]*","",c.strip(),flags=re.I).strip()
def get_battery():
    if psutil is None: return "Sir, psutil install kijiye."
    try:
        b=psutil.sensors_battery()
        if b is None: return "Sir, battery info nahi mili."
        return f"Sir, battery {round(b.percent)}% hai, charger {'laga' if b.power_plugged else 'nahi laga'} hai."
    except: return "Sir, battery nahi padh paya."
def system_info():
    if psutil is None: return "Sir, psutil chahiye."
    try: return f"Sir, CPU {psutil.cpu_percent()}%, RAM {psutil.virtual_memory().percent}% use ho rahi hai."
    except: return "Sir, system info nahi mili."

def handle_command(command):
    command=clean_command(command)
    if not command: speak("Sir, command poori nahi boli."); return
    lower=command.lower(); set_status("PROCESSING...")
    if lower in {"ja","jar","hmm"}: speak("Sir, poora boliye."); return
    if any(w in lower for w in ("plus","minus","multiply","divide","+","-","*","/","kitna hota","calculate")):
        expr=re.sub(r"(?i)(jarvis|calculate|kitna hota hai|kitna hota|batao|karo)","",command).strip()
        ans=calc(expr)
        if ans: speak(ans); return
    if any(w in lower for w in ("weather","mausam")): speak(get_weather("Meerut")); return
    if any(w in lower for w in ("news","khabar")): speak(get_news()); return
    if "joke" in lower or "hasao" in lower: speak(tell_joke()); return
    if "shayari" in lower: speak(tell_shayari()); return
    if any(w in lower for w in ("motivation","himmat")): speak(tell_motivation()); return
    if "screenshot" in lower: speak(screenshot()); return
    if "wikipedia" in lower or "kya hai" in lower or "kaun hai" in lower:
        q=re.sub(r"(?i)(wikipedia|kya hai|kaun hai|jarvis|batao)","",command).strip()
        if len(q)>2: speak(get_wiki(q)); return
    if "volume" in lower or "awaaz" in lower:
        if any(w in lower for w in ("badhao","tez","up")): speak(set_volume("up")); return
        if any(w in lower for w in ("kam","down","dheemi")): speak(set_volume("down")); return
        if "mute" in lower: speak(set_volume("mute")); return
    if "brightness" in lower:
        m=re.search(r"(\d+)",lower); v=int(m.group(1)) if m else 70
        speak(set_brightness(max(10,min(100,v)))); return
    if "lock" in lower: speak("System lock kar raha hu."); subprocess.Popen(["rundll32.exe","user32.dll,LockWorkStation"]); return
    if "shutdown" in lower: speak("10 sec me shutdown."); subprocess.Popen(["shutdown","/s","/t","10"]); return
    if "restart" in lower: speak("Restart kar raha hu."); subprocess.Popen(["shutdown","/r","/t","5"]); return
    if "sleep" in lower: speak("Sleep me ja raha hu."); subprocess.Popen(["rundll32.exe","powrprof.dll,SetSuspendState","0,1,0"]); return
    if any(w in lower for w in ("system","cpu","ram")): speak(system_info()); return
    if lower.startswith(("note save ","save note ","note likho ")): speak(save_note(re.sub(r"^(note save|save note|note likho)\s*","",command,flags=re.I))); return
    if "notes" in lower: speak(read_notes()); return
    if "pdf" in lower: ui_queue.put(("choose_pdf",)); return
    rm=re.match(r"^(?:remind me in|reminder in)\s+(\d+)\s+(minute|minutes|min|hour|hours)\s+(?:to\s+)?(.+)$",command,flags=re.I)
    if not rm: rm=re.match(r"^reminder\s+(\d+)\s+(minute|minutes|min|hour|hours)\s+baad\s+(.+)$",command,flags=re.I)
    if rm:
        amt=int(rm.group(1)); mins=amt*60 if rm.group(2).lower().startswith("hour") else amt; speak(add_reminder(mins,rm.group(3).strip())); return
    if "reminder" in lower: speak(show_reminders()); return
    if any(w in lower for w in ("time","samay","baje")): speak(f"Sir, time hai {datetime.datetime.now().strftime('%I:%M %p')}"); return
    if any(w in lower for w in ("date","tarikh","today")): speak(f"Sir, aaj {datetime.datetime.now().strftime('%d %B %Y')} hai"); return
    if "battery" in lower or "charge" in lower: speak(get_battery()); return
    if "whatsapp" in lower: webbrowser.open("https://web.whatsapp.com"); speak("WhatsApp khol diya sir."); return
    if any(w in lower for w in ("kahan","where","location","map")):
        q=re.sub(r"\b(kahan|kaha|where|hai|location|map)\b"," ",command,flags=re.I).strip() or "Meerut"
        webbrowser.open("https://www.google.com/maps/search/?api=1&query="+urllib.parse.quote_plus(q)); speak(f"Sir, {q} Maps pe dikha raha hu."); return
    if any(w in lower for w in ("play","song","gana","bajao")):
        song=re.sub(r"\b(play|song|gana|bajao|chalao)\b"," ",command,flags=re.I).strip() or "trending songs"
        webbrowser.open("https://www.youtube.com/results?search_query="+urllib.parse.quote_plus(song)); speak(f"Sir, {song} YouTube pe chala raha hu."); return
    if "search" in lower or "dhoondo" in lower:
        q=re.sub(r"\b(search|dhoondo)\b"," ",command,flags=re.I).strip()
        webbrowser.open("https://www.google.com/search?q="+urllib.parse.quote_plus(q)); speak(f"Sir, {q} search kar raha hu."); return
    if any(w in lower for w in ("open","kholo")):
        webs={"youtube":"https://www.youtube.com","google":"https://www.google.com","instagram":"https://www.instagram.com","facebook":"https://www.facebook.com","netflix":"https://www.netflix.com","gmail":"https://mail.google.com","github":"https://github.com","linkedin":"https://www.linkedin.com"}
        for n,u in webs.items():
            if n in lower: webbrowser.open(u); speak(f"Sir, {n} khol diya."); return
        apps={"notepad":["notepad.exe"],"calculator":["calc.exe"],"calc":["calc.exe"],"paint":["mspaint.exe"],"explorer":["explorer.exe"],"vs code":["code"],"vscode":["code"]}
        for n,a in apps.items():
            if n in lower:
                try: subprocess.Popen(a); speak(f"Sir, {n} khol diya.")
                except: speak(f"Sir, {n} nahi mila.")
                return
        speak("Sir, ye app list me nahi hai."); return
    if any(w in lower for w in ("stop","exit","bye","band karo")): speak(f"Goodbye {USER_NAME} sir!"); set_status("OFFLINE"); ui_queue.put(("close_after_speech",)); return
    # BAaki sab sawal - Gemini + Wikipedia fallback
    speak(ask_gemini(command))

def run_safe(cmd):
    if not busy_lock.acquire(blocking=False): set_status("BUSY..."); return
    try: handle_command(cmd)
    except Exception as e: speak(f"Error: {e}")
    finally: busy_lock.release()
    if not closing.is_set(): set_status("ONLINE")
def speech_worker():
    eng=get_tts()
    while not closing.is_set():
        try: t=speech_queue.get(timeout=0.3)
        except queue.Empty: continue
        if t is None: break
        if eng is None: continue
        try: eng.say(t); eng.runAndWait()
        except: pass
    if eng:
        try: eng.stop()
        except: pass
def voice_loop():
    try: mic=sr.Microphone()
    except Exception as e: set_status(f"MIC ERROR: {e}"); return
    set_status("ONLINE - BOLIYEE SIR")
    while not stop_voice.is_set() and not closing.is_set():
        try:
            with mic as src:
                set_status("ONLINE - WAITING FOR 'JARVIS'")
                try: circle_label.config(fg="#00D9FF", text="○")
                except: pass
                recognizer.adjust_for_ambient_noise(src, duration=0.3)
                audio=recognizer.listen(src, timeout=5, phrase_time_limit=3)
            try:
                wake=recognizer.recognize_google(audio, language=SPEECH_LANGUAGE).lower()
                if not any(w in wake for w in ["jarvis","javis","jarvish","service"]): continue
                set_status("YES SIR, BOLIYEE...")
                speak("Yes sir, boliye, sun raha hoon.")
                with mic as src2:
                    recognizer.adjust_for_ambient_noise(src2, duration=0.3)
                    try: cmd_audio=recognizer.listen(src2, timeout=8, phrase_time_limit=8)
                    except sr.WaitTimeoutError:
                        speak("Sir, aapne kuch bola nahi."); continue
                try:
                    cmd=recognizer.recognize_google(cmd_audio, language=SPEECH_LANGUAGE)
                    show_message("user", cmd); run_safe(cmd)
                    time.sleep(1)
                    speak("Sir, ho gaya.")
                    set_status("ONLINE")
                except sr.UnknownValueError:
                    speak("Sir, samajh nahi aaya."); continue
            except sr.UnknownValueError: continue
            except sr.RequestError: time.sleep(1); continue
        except sr.WaitTimeoutError: set_status("ONLINE - WAITING FOR 'JARVIS'"); continue
        except Exception as e: time.sleep(1); continue
    set_status("VOICE STOPPED")
def add_chat(s,m):
    chat.configure(state="normal")
    if s=="user": chat.insert(tk.END,f"\n  {USER_NAME}  \n","un"); chat.insert(tk.END,f"  {m}  \n","um")
    else: chat.insert(tk.END,f"\n  {ASSISTANT_NAME}  \n","jn"); chat.insert(tk.END,f"  {m}  \n","jm")
    chat.configure(state="disabled"); chat.see(tk.END)
def send_msg(e=None):
    c=entry.get().strip()
    if not c: return
    entry.delete(0,tk.END); add_chat("user",c); threading.Thread(target=run_safe,args=(c,),daemon=True).start()
def start_voice():
    if voice_button["text"]=="● VOICE ON": return
    stop_voice.clear(); voice_button.config(text="● VOICE ON",bg="#00FF88",fg="black"); threading.Thread(target=voice_loop,daemon=True).start()
def stop_listening(): stop_voice.set(); voice_button.config(text="🎙️ START VOICE",bg="#0EA5E9",fg="white")
def proc_q():
    try:
        while True:
            it=ui_queue.get_nowait(); k=it[0]
            if k=="chat": add_chat(it[1],it[2])
            elif k=="status":
                status_label.config(text=f"● {it[1]}")
                if "YES SIR" in it[1]: circle_label.config(fg="#00FF88",text="◉")
                elif "PROCESSING" in it[1]: circle_label.config(fg="#FFB800",text="◎")
                else: circle_label.config(fg="#00D9FF",text="○")
            elif k=="choose_pdf": choose_pdf()
            elif k=="close_after_speech": root.after(1800,close_app)
    except queue.Empty: pass
    if not closing.is_set(): check_due(); root.after(1000,proc_q)
def close_app():
    if closing.is_set(): return
    closing.set(); stop_voice.set(); speech_queue.put(None); root.destroy()
root=tk.Tk(); root.title("J.A.R.V.I.S - AI ASSISTANT"); root.geometry("1050x720"); root.configure(bg="#050A14")
header=tk.Frame(root,bg="#0A1628",height=130); header.pack(fill="x"); header.pack_propagate(False)
lh=tk.Frame(header,bg="#0A1628"); lh.pack(side="left",padx=20)
circle_label=tk.Label(lh,text="○",font=("Segoe UI",55),fg="#00D9FF",bg="#0A1628"); circle_label.pack()
mh=tk.Frame(header,bg="#0A1628"); mh.pack(side="left")
tk.Label(mh,text="J.A.R.V.I.S",font=("Segoe UI",32,"bold"),fg="#00D9FF",bg="#0A1628").pack(anchor="w")
tk.Label(mh,text="Just A Rather Very Intelligent System",font=("Segoe UI",9,"italic"),fg="#7DD3FC",bg="#0A1628").pack(anchor="w")
tk.Label(mh,text="GEMINI POWERED • WAKE WORD: JARVIS • MADE FOR LALIT",font=("Segoe UI",8,"bold"),fg="#64748B",bg="#0A1628").pack(anchor="w")
rh=tk.Frame(header,bg="#0A1628"); rh.pack(side="right",padx=25)
status_label=tk.Label(rh,text="● ONLINE",font=("Segoe UI",11,"bold"),fg="#00FF88",bg="#0A1628"); status_label.pack()
tk.Label(rh,text=f"USER: {USER_NAME.upper()}",font=("Segoe UI",9,"bold"),fg="white",bg="#1E293B",padx=10,pady=4).pack(pady=(8,0))
chat=scrolledtext.ScrolledText(root,font=("Segoe UI",11),bg="#0B1220",fg="#E2E8F0",wrap=tk.WORD,bd=0,padx=18,pady=15); chat.pack(fill="both",expand=True,padx=20,pady=10)
chat.tag_config("un",foreground="#38BDF8",font=("Segoe UI",10,"bold")); chat.tag_config("um",foreground="white",font=("Segoe UI",11))
chat.tag_config("jn",foreground="#00FF88",font=("Segoe UI",10,"bold")); chat.tag_config("jm",foreground="#D1FAE5",font=("Segoe UI",11)); chat.configure(state="disabled")
qf=tk.Frame(root,bg="#050A14"); qf.pack(fill="x",padx=20,pady=(0,8))
def qc(c): add_chat("user",c); threading.Thread(target=run_safe,args=(c,),daemon=True).start()
for txt,cmd in [("🌦️ Weather","weather batao"),("📰 News","news sunao"),("🔋 Battery","battery kitni hai"),("😂 Joke","joke sunao"),("📸 Screenshot","screenshot lo"),("💪 Motivation","motivation do"),("🧮 Calculator","25 + 35")]:
    tk.Button(qf,text=txt,font=("Segoe UI",9,"bold"),bg="#1E293B",fg="white",bd=0,padx=12,pady=7,cursor="hand2",command=lambda c=cmd: qc(c)).pack(side="left",padx=3)
inf=tk.Frame(root,bg="#050A14"); inf.pack(fill="x",padx=20,pady=8)
entry=tk.Entry(inf,font=("Segoe UI",12),bg="#1E293B",fg="white",insertbackground="#00D9FF",bd=0); entry.pack(side="left",fill="x",expand=True,ipady=14,padx=(0,10)); entry.bind("<Return>",send_msg)
entry.insert(0,"Jarvis se kuch puchiye..."); entry.bind("<FocusIn>",lambda e: entry.delete(0,tk.END) if entry.get()=="Jarvis se kuch puchiye..." else None)
tk.Button(inf,text="SEND ➤",font=("Segoe UI",11,"bold"),bg="#00D9FF",fg="black",bd=0,padx=28,pady=12,cursor="hand2",command=send_msg).pack(side="left")
bf=tk.Frame(root,bg="#050A14"); bf.pack(fill="x",padx=20,pady=(0,18))
voice_button=tk.Button(bf,text="🎙️ START VOICE",font=("Segoe UI",11,"bold"),bg="#0EA5E9",fg="white",bd=0,padx=30,pady=13,cursor="hand2",command=start_voice); voice_button.pack(side="left",padx=5)
tk.Button(bf,text="⏹ STOP",font=("Segoe UI",11,"bold"),bg="#EF4444",fg="white",bd=0,padx=25,pady=13,cursor="hand2",command=stop_listening).pack(side="left",padx=5)
tk.Button(bf,text="✕ EXIT",font=("Segoe UI",11,"bold"),bg="#334155",fg="white",bd=0,padx=25,pady=13,cursor="hand2",command=close_app).pack(side="right",padx=5)
add_chat("assistant",f"Hello {USER_NAME} sir! Main aapka JARVIS hoon. Boliye, kya karu? 😎")
threading.Thread(target=speech_worker,daemon=True).start(); proc_q(); root.protocol("WM_DELETE_WINDOW",close_app)
root.after(1000, start_voice)
root.mainloop()
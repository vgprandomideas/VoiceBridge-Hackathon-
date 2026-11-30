import streamlit as st
import sqlite3, secrets, os
from contextlib import contextmanager
import streamlit.components.v1 as components
import json
from urllib.parse import urlencode
import re
import time
import requests
from functools import lru_cache
import tempfile
import base64

AI_BASE=os.environ.get('VOICEBRIDGE_AI_URL','https://voicebridge.speakguru.workers.dev').rstrip('/')
LOCALES={'en':'en-IN','ta':'ta-IN','hi':'hi-IN','te':'te-IN','ml':'ml-IN','kn':'kn-IN','bn':'bn-IN','mr':'mr-IN','gu':'gu-IN','pa':'pa-IN','or':'or-IN','as':'as-IN','ur':'ur-PK'}

@lru_cache(maxsize=1)
def speech_model():
    from faster_whisper import WhisperModel
    return WhisperModel("tiny", device="cpu", compute_type="int8")

def transcribe_local(audio, language=None):
    try:
        if len(audio)<=2000000:
            response=requests.post(AI_BASE+"/api/transcribe",json={"audio":base64.b64encode(audio).decode("ascii"),"language":LOCALES.get(language,"")},timeout=45)
            response.raise_for_status()
            result=response.json().get("text","").strip()
            if result: return result
    except Exception as exc:
        print("Worker speech recognition failed:",type(exc).__name__,flush=True)
    with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
        tmp.write(audio); tmp.flush()
        segments, _ = speech_model().transcribe(tmp.name, beam_size=1, vad_filter=True, language=language)
        return " ".join(seg.text.strip() for seg in segments).strip()

st.set_page_config(page_title="VoiceBridge", page_icon="🎙️", layout="centered")
@contextmanager
def db():
    con=sqlite3.connect(os.environ.get("VOICEBRIDGE_DB","voicebridge.sqlite"),timeout=15)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS groups (id TEXT PRIMARY KEY, name TEXT, token TEXT UNIQUE)")
        con.execute("CREATE TABLE IF NOT EXISTS residents (id TEXT PRIMARY KEY, gid TEXT, name TEXT, token TEXT UNIQUE)")
        con.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, rid TEXT, sender TEXT, body TEXT, status TEXT DEFAULT 'New')")
        if "expires" not in [r[1] for r in con.execute("PRAGMA table_info(residents)")]:
            con.execute("ALTER TABLE residents ADD COLUMN expires INTEGER NOT NULL DEFAULT 0")
        con.execute("CREATE TABLE IF NOT EXISTS reverse_invites (code TEXT PRIMARY KEY, gid TEXT, expires INTEGER)")
        if "audio" not in [r[1] for r in con.execute("PRAGMA table_info(messages)")]:
            con.execute("ALTER TABLE messages ADD COLUMN audio BLOB")
        if "source_lang" not in [r[1] for r in con.execute("PRAGMA table_info(messages)")]:
            con.execute("ALTER TABLE messages ADD COLUMN source_lang TEXT")
        con.execute("CREATE TABLE IF NOT EXISTS translations (mid INTEGER, lang TEXT, body TEXT, PRIMARY KEY(mid,lang))")
        con.execute("CREATE TABLE IF NOT EXISTS paired_rooms (rid TEXT PRIMARY KEY)")
        con.execute("CREATE TABLE IF NOT EXISTS room_disconnects (rid TEXT PRIMARY KEY, generation TEXT NOT NULL)")
        con.execute("CREATE TABLE IF NOT EXISTS presence (rid TEXT, role TEXT, seen INTEGER, PRIMARY KEY(rid,role))")
        yield con
        con.commit()
    finally:
        con.close()

def token():
    return secrets.token_urlsafe(32)

def invite_code(con):
    while True:
        code="".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(10))
        if not con.execute("SELECT 1 FROM residents WHERE token=? UNION SELECT 1 FROM reverse_invites WHERE code=?",(code,code)).fetchone():
            return code

def resolve_invite(con, raw, now=None):
    now=int(time.time()) if now is None else now
    raw=raw.strip()
    normalized=re.sub(r"[\s-]","",raw).upper()
    receiver=con.execute("SELECT token,expires,id FROM residents WHERE token IN (?,?)",(raw,normalized)).fetchone()
    helper=con.execute("SELECT groups.token,reverse_invites.expires,residents.id FROM reverse_invites JOIN groups ON groups.id=reverse_invites.gid JOIN residents ON residents.gid=groups.id WHERE code=?",(normalized,)).fetchone()
    for match in (receiver,helper):
        if match and match[1]>now:
            con.execute("INSERT OR IGNORE INTO paired_rooms VALUES (?)",(match[2],))
            return match[0],""
    if raw and con.execute("SELECT 1 FROM groups WHERE token=?",(raw,)).fetchone():
        return raw,""
    if receiver or helper:
        return "","This code has expired. Ask the sender to renew it."
    return "","Code not found on this server. Both browsers must open the same VoiceBridge address and Docker instance."

def share_invite(code, role):
    base=os.environ.get("VOICEBRIDGE_PUBLIC_URL","").strip()
    if not base:
        host=st.context.headers.get("Host","")
        if re.fullmatch(r"[A-Za-z0-9.\-]+(?::[0-9]+)?",host):
            scheme="http" if host.split(":")[0] in ("localhost","127.0.0.1") or re.fullmatch(r"[0-9.]+",host.split(":")[0]) else "https"
            base=scheme+"://"+host
        else:
            st.caption("Open the same VoiceBridge server on both devices and enter the connection code manually.")
            return
    link=base.rstrip("/")+"/?"+urlencode({"join":code,"role":role})
    message="Join me on VoiceBridge. Connection code: "+code+" (valid for 3 minutes). Open: "+link
    st.link_button("Share via WhatsApp","https://wa.me/?"+urlencode({"text":message}),use_container_width=True)
    st.code(link,language=None)

LANGUAGES={"English":"en","Tamil — தமிழ்":"ta","Hindi — हिन्दी":"hi","Kannada — ಕನ್ನಡ":"kn","Telugu — తెలుగు":"te"}

UI_TEXT={
"te":{"Send a message":"సందేశం పంపండి","Send text":"వచనం పంపండి","Send voice":"వాయిస్ పంపండి","Conversation":"సంభాషణ","Quick phrases":"త్వరిత వాక్యాలు","Type or dictate a message":"సందేశాన్ని టైప్ చేయండి లేదా మాట్లాడండి","Record voice — tap microphone, then stop":"గొంతును రికార్డ్ చేయండి","Acknowledge":"అందినట్లు నిర్ధారించండి","Disconnect":"కనెక్షన్ ముగించండి","I need water":"నాకు నీళ్లు కావాలి","I need food":"నాకు ఆహారం కావాలి","Please help me":"దయచేసి నాకు సహాయం చేయండి","I feel unwell":"నాకు ఆరోగ్యం బాగోలేదు","I need the toilet":"నేను మరుగుదొడ్డికి వెళ్లాలి","Thank you":"ధన్యవాదాలు","I am coming":"నేను వస్తున్నాను","How can I help?":"నేను ఎలా సహాయం చేయగలను?","Please wait":"దయచేసి వేచి ఉండండి","I understand":"నాకు అర్థమైంది"},
"kn":{"Send a message":"ಸಂದೇಶ ಕಳುಹಿಸಿ","Send text":"ಪಠ್ಯ ಕಳುಹಿಸಿ","Send voice":"ಧ್ವನಿ ಕಳುಹಿಸಿ","Conversation":"ಸಂಭಾಷಣೆ","Quick phrases":"ತ್ವರಿತ ನುಡಿಗಟ್ಟುಗಳು","Type or dictate a message":"ಸಂದೇಶವನ್ನು ಟೈಪ್ ಮಾಡಿ ಅಥವಾ ಮಾತನಾಡಿ","Record voice — tap microphone, then stop":"ಧ್ವನಿ ದಾಖಲಿಸಿ","Acknowledge":"ಸ್ವೀಕೃತಿಯನ್ನು ದೃಢಪಡಿಸಿ","Disconnect":"ಸಂಪರ್ಕ ಕಡಿತಗೊಳಿಸಿ","I need water":"ನನಗೆ ನೀರು ಬೇಕು","I need food":"ನನಗೆ ಆಹಾರ ಬೇಕು","Please help me":"ದಯವಿಟ್ಟು ಸಹಾಯ ಮಾಡಿ","I feel unwell":"ನನಗೆ ಹುಷಾರಿಲ್ಲ","I need the toilet":"ನಾನು ಶೌಚಾಲಯಕ್ಕೆ ಹೋಗಬೇಕು","Thank you":"ಧನ್ಯವಾದಗಳು","I am coming":"ನಾನು ಬರುತ್ತಿದ್ದೇನೆ","How can I help?":"ನಾನು ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?","Please wait":"ದಯವಿಟ್ಟು ಕಾಯಿರಿ","I understand":"ನನಗೆ ಅರ್ಥವಾಯಿತು"},

"ta":{"Send a message":"செய்தி அனுப்பவும்","Send text":"உரை அனுப்பவும்","Send voice":"குரல் அனுப்பவும்","Conversation":"உரையாடல்","Quick phrases":"விரைவுச் சொற்றொடர்கள்","Type or dictate a message":"செய்தியைத் தட்டச்சு செய்யவும் அல்லது பேசவும்","Record voice — tap microphone, then stop":"குரலைப் பதிவு செய்யவும்","Acknowledge":"பெற்றதை உறுதிப்படுத்தவும்","Disconnect":"இணைப்பைத் துண்டிக்கவும்","I need water":"எனக்கு தண்ணீர் வேண்டும்","I need food":"எனக்கு உணவு வேண்டும்","Please help me":"தயவுசெய்து உதவுங்கள்","I feel unwell":"எனக்கு உடல்நிலை சரியில்லை","I need the toilet":"நான் கழிப்பறைக்குச் செல்ல வேண்டும்","Thank you":"நன்றி","I am coming":"நான் வருகிறேன்","How can I help?":"நான் எப்படி உதவலாம்?","Please wait":"தயவுசெய்து காத்திருக்கவும்","I understand":"எனக்குப் புரிகிறது"},
"hi":{"Send a message":"संदेश भेजें","Send text":"लिखित संदेश भेजें","Send voice":"आवाज़ भेजें","Conversation":"बातचीत","Quick phrases":"त्वरित वाक्य","Type or dictate a message":"संदेश लिखें या बोलें","Record voice — tap microphone, then stop":"आवाज़ रिकॉर्ड करें","Acknowledge":"प्राप्ति की पुष्टि करें","Disconnect":"कनेक्शन समाप्त करें","I need water":"मुझे पानी चाहिए","I need food":"मुझे खाना चाहिए","Please help me":"कृपया मेरी मदद करें","I feel unwell":"मेरी तबीयत ठीक नहीं है","I need the toilet":"मुझे शौचालय जाना है","Thank you":"धन्यवाद","I am coming":"मैं आ रहा हूँ","How can I help?":"मैं कैसे मदद कर सकता हूँ?","Please wait":"कृपया प्रतीक्षा करें","I understand":"मैं समझ गया"}
}
for locale, labels in {"ta":{"Type":"தட்டச்சு","Speak":"பேசுங்கள்","Tap microphone to speak":"பேச மைக்ரோஃபோனை அழுத்தவும்","Connected":"இணைக்கப்பட்டது","Received":"பெறப்பட்டது","You":"நீங்கள்","Listen to message":"கேளுங்கள்","Language and accessibility settings":"மொழி மற்றும் அணுகல் அமைப்புகள்","Send text":"உரையை அனுப்பவும்","Send voice":"குரலை அனுப்பவும்","Type or dictate a message":"செய்தியைத் தட்டச்சு செய்யவும் அல்லது பேசவும்","Disconnect":"இணைப்பைத் துண்டிக்கவும்","Acknowledged":"உறுதிப்படுத்தப்பட்டது"},"hi":{"Type":"लिखें","Speak":"बोलें","Tap microphone to speak":"बोलने के लिए माइक्रोफ़ोन दबाएँ","Connected":"कनेक्टेड","Received":"प्राप्त","You":"आप","Listen to message":"सुनें","Language and accessibility settings":"भाषा और सुगम्यता सेटिंग्स","Send text":"टेक्स्ट भेजें","Send voice":"आवाज़ भेजें","Type or dictate a message":"संदेश लिखें या बोलें","Disconnect":"कनेक्शन समाप्त करें","Acknowledged":"पुष्टि हुई"},"kn":{"Type":"ಟೈಪ್ ಮಾಡಿ","Speak":"ಮಾತನಾಡಿ","Tap microphone to speak":"ಮಾತನಾಡಲು ಮೈಕ್ರೋಫೋನ್ ಒತ್ತಿ","Connected":"ಸಂಪರ್ಕಗೊಂಡಿದೆ","Received":"ಸ್ವೀಕರಿಸಲಾಗಿದೆ","You":"ನೀವು","Listen to message":"ಆಲಿಸಿ","Language and accessibility settings":"ಭಾಷೆ ಮತ್ತು ಪ್ರವೇಶಿಸುವಿಕೆ ಸೆಟ್ಟಿಂಗ್‌ಗಳು","Send text":"ಪಠ್ಯ ಕಳುಹಿಸಿ","Send voice":"ಧ್ವನಿ ಕಳುಹಿಸಿ","Type or dictate a message":"ಸಂದೇಶ ಟೈಪ್ ಮಾಡಿ ಅಥವಾ ಮಾತನಾಡಿ","Disconnect":"ಸಂಪರ್ಕ ಕಡಿತಗೊಳಿಸಿ","Acknowledged":"ದೃಢಪಡಿಸಲಾಗಿದೆ"},"te":{"Type":"టైప్ చేయండి","Speak":"మాట్లాడండి","Tap microphone to speak":"మాట్లాడటానికి మైక్రోఫోన్ నొక్కండి","Connected":"కనెక్ట్ అయింది","Received":"అందింది","You":"మీరు","Listen to message":"వినండి","Language and accessibility settings":"భాష మరియు ప్రాప్యత సెట్టింగ్‌లు","Send text":"వచనం పంపండి","Send voice":"వాయిస్ పంపండి","Type or dictate a message":"సందేశాన్ని టైప్ చేయండి లేదా మాట్లాడండి","Disconnect":"కనెక్షన్ ముగించండి","Acknowledged":"నిర్ధారించబడింది"}}.items():
    UI_TEXT.setdefault(locale,{}).update(labels)

@st.cache_data(ttl=86400,max_entries=512,show_spinner=False)
def ui_translate(value,lang):
    if lang=="en": return value
    if value in UI_TEXT.get(lang,{}): return UI_TEXT[lang][value]
    try:
        response=requests.get("https://translate.googleapis.com/translate_a/single",params={"client":"gtx","sl":"en","tl":lang,"dt":"t","q":value},timeout=(2,3))
        response.raise_for_status()
        return "".join(p[0] or "" for p in response.json()[0]).strip() or value
    except Exception:
        return value
def tr(value):
    return ui_translate(value,LANGUAGES.get(st.session_state.get("ui_language","English"),"en"))

def translate_message(mid, body, target, source=None):
    with db() as con:
        row=con.execute("SELECT body FROM translations WHERE mid=? AND lang=?",(mid,target)).fetchone()
    if row:
        return row[0]
    if source == target:
        return body
    if source in LOCALES and target in LOCALES:
        try:
            response=requests.post(AI_BASE+"/api/translate",json={"text":body,"source":LOCALES[source],"target":LOCALES[target]},timeout=30)
            response.raise_for_status()
            translated=response.json().get("translated","").strip()
            if translated:
                with db() as con:
                    con.execute("INSERT OR REPLACE INTO translations VALUES (?,?,?)",(mid,target,translated))
                return translated
        except Exception as exc:
            print("Worker translation failed:",type(exc).__name__,flush=True)
    params={"client":"gtx","sl":"auto","tl":target,"dt":"t","q":body}
    for host in ("translate.googleapis.com","translate.google.com"):
        try:
            response=requests.get("https://"+host+"/translate_a/single",params=params,headers={"User-Agent":"Mozilla/5.0"},timeout=5)
            response.raise_for_status()
            translated="".join(part[0] or "" for part in response.json()[0]).strip()
            if translated:
                with db() as con:
                    con.execute("INSERT OR REPLACE INTO translations VALUES (?,?,?)",(mid,target,translated))
                return translated
        except Exception as exc:
            print("Translation endpoint failed:",host,type(exc).__name__,flush=True)
    try:
        from deep_translator import GoogleTranslator
        translated=GoogleTranslator(source="auto",target=target).translate(body)
        if translated:
            with db() as con:
                con.execute("INSERT OR REPLACE INTO translations VALUES (?,?,?)",(mid,target,translated))
            return translated
    except Exception as exc:
        print("Translation fallback failed:",type(exc).__name__,flush=True)
    return None

def speech_audio(body, lang):
    try:
        from gtts import gTTS
        from io import BytesIO
        output=BytesIO()
        gTTS(text=body,lang=lang,timeout=(4,8)).write_to_fp(output)
        return output.getvalue()
    except Exception:
        return None

def speak(body, lang="en"):
    safe=json.dumps(body).replace("<","\\u003c")
    locale=LOCALES.get(lang,lang)
    components.html('<button onclick="play()">Listen to message</button><span id="status" role="status"></span><script>function play(){let status=document.getElementById("status");if(!window.speechSynthesis){status.textContent=" Speech playback unsupported";return;}speechSynthesis.cancel();let u=new SpeechSynthesisUtterance('+safe+');u.lang='+json.dumps(locale)+';let voices=speechSynthesis.getVoices();let v=voices.find(x=>x.lang.toLowerCase()===u.lang.toLowerCase())||voices.find(x=>x.lang.split("-")[0]===u.lang.split("-")[0]);if(!v){status.textContent=" No installed voice for this language. Try online audio playback if available.";return;}u.voice=v;u.rate=0.9;u.onerror=()=>status.textContent=" Playback failed; check device speech settings";u.onstart=()=>status.textContent=" Playing";u.onend=()=>status.textContent="";speechSynthesis.speak(u);}</script>',height=55)


st.markdown("""<style>
:root {--vb-ink:#172d39;--vb-teal:#087b70;--vb-muted:#526874;--vb-line:#d9e4e7;}
.stApp {background:#f3f7f8;color:var(--vb-ink);}
[data-testid="stHeader"] {background:#f3f7f8;}
.block-container {max-width:800px;padding:2rem 1.5rem 3rem;}
.stApp h1,.stApp h2,.stApp h3 {letter-spacing:-.035em;color:var(--vb-ink);font-weight:650;}
.stApp p,.stApp label {line-height:1.55;}
.stButton button,.stFormSubmitButton button,.stLinkButton a {min-height:48px;border-radius:12px;font-weight:600;transition:background .15s;}
.stButton button[kind="primary"],.stFormSubmitButton button[kind="primary"] {background:#087b70;border-color:#087b70;color:white;}
.stButton button:focus-visible,.stLinkButton a:focus-visible {outline:3px solid #e6a62b;outline-offset:3px;}
[data-testid="stTextArea"] textarea {font-size:1.08rem;line-height:1.55;min-height:100px;}
[data-testid="stForm"],[data-testid="stExpander"] {background:#fff;border:1px solid var(--vb-line);border-radius:16px;}
[data-testid="stChatMessage"] {background:white;border:1px solid var(--vb-line);border-radius:18px;padding:16px;margin:8px 0;box-shadow:0 2px 6px #172d3906;}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {background:#e8f5f1;border-color:#c8e5dd;}
[data-testid="stChatMessage"] [data-testid="stText"] {white-space:pre-wrap;overflow-wrap:anywhere;font-size:1.05rem;}
[data-testid="stAlert"] {border-radius:12px;}
[data-testid="stAudioInput"] {background:white;border:1px solid var(--vb-line);border-radius:14px;padding:10px;}
.vb-brand {background:linear-gradient(125deg,#103c45,#087b70);border-radius:20px;padding:26px 28px;color:white;margin-bottom:24px;box-shadow:0 8px 24px #103c4515;}
.vb-brand .eyebrow {font-size:.72rem;font-weight:700;letter-spacing:.16em;color:#c6f0e6;text-transform:uppercase;}
.vb-brand h1 {color:white;margin:6px 0;font-size:2.15rem;letter-spacing:-.04em;}
.vb-brand p {color:#e5f5f2;margin:0;font-size:1rem;}
@media(max-width:600px){.block-container{padding:1rem .85rem 2rem;}.vb-brand{padding:20px;border-radius:16px;margin-bottom:16px;}.vb-brand h1{font-size:1.8rem;}[data-testid="stChatMessage"]{padding:12px;}.stButton button{min-height:50px;}}

/* Keep the application inside the viewport, including on narrow phones. */
.block-container {width:100%;box-sizing:border-box;margin-inline:auto;padding-top:4rem;}
[data-testid="stMainBlockContainer"] {box-sizing:border-box;min-width:0;}
[data-testid="stVerticalBlock"],[data-testid="stHorizontalBlock"],[data-testid="stColumn"],[data-testid="stChatMessageContent"] {min-width:0;}
[data-testid="stCodeBlock"],[data-testid="stCodeBlock"] pre {max-width:100%;overflow-x:auto;}
[data-testid="stMarkdownContainer"],[data-testid="stChatMessageContent"] {overflow-wrap:anywhere;}
[data-testid="stAudio"],[data-testid="stAudioInput"],audio,iframe {max-width:100%;}
@media(max-width:600px){
 .block-container {width:100%;padding:3.75rem max(16px,env(safe-area-inset-right)) 2rem max(16px,env(safe-area-inset-left));}
 .vb-brand {padding:20px 16px;margin-bottom:12px;}
 [data-testid="stChatMessage"] {padding:12px;min-width:0;}
 [data-testid="stHorizontalBlock"] {gap:8px;}
 [data-testid="stButton"] button,[data-testid="stLinkButton"] a {white-space:normal;overflow-wrap:anywhere;}
}
</style>""",unsafe_allow_html=True)
st.markdown('<div class="vb-brand"><div class="eyebrow">Accessible communication</div><h1>VoiceBridge</h1><p>Speak, type and connect in your own language.</p></div>',unsafe_allow_html=True)
for language_key in ("ui_language","preferred_language","source_language"):
    if language_key in st.session_state and st.session_state[language_key] not in LANGUAGES:
        st.session_state[language_key]="English"
def sync_language():
    st.session_state["preferred_language"]=st.session_state.ui_language
    st.session_state["source_language"]=st.session_state.ui_language
st.selectbox("Language / மொழி / भाषा / ಭಾಷೆ / భాష",list(LANGUAGES),key="ui_language",on_change=sync_language)
def show_guide():
    st.markdown("""<style>
    .vb-guide {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:12px 0;}
    .vb-step {background:white;border:1px solid #d9e4e7;border-radius:14px;padding:16px;min-width:0;overflow-wrap:anywhere;}
    .vb-step svg {width:36px;height:36px;display:block;margin-bottom:10px;color:#087b70;}
    .vb-step strong {display:block;font-size:1.05rem;color:#172d39;margin-bottom:6px;}
    .vb-step p {font-size:.92rem;color:#526874;margin:0;}
    @media(max-width:380px){.vb-guide{grid-template-columns:1fr;}}
    </style>""",unsafe_allow_html=True)
    from html import escape
    def cards(items):
        parts=[]
        for path,title,description in items:
            parts.append('<div class="vb-step"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'+path+'</svg><strong>'+escape(tr(title))+'</strong><p>'+escape(tr(description))+'</p></div>')
        st.markdown('<div class="vb-guide">'+''.join(parts)+'</div>',unsafe_allow_html=True)
    st.subheader(tr("What is VoiceBridge?"))
    st.write(tr("A simple communication aid for people with speech difficulties, older adults, caregivers and people who speak different languages."))
    cards([
        ('<path d="M3 4h18v13H8l-5 4z"/><path d="M7 8h10M7 12h7"/>',"Type or speak","Send text, dictate with Wispr Flow, or record your voice."),
        ('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c-5 5-5 13 0 18M12 3c5 5 5 13 0 18"/>',"Your language","Read translations and listen in your preferred language."),
        ('<circle cx="8" cy="6" r="3"/><circle cx="17" cy="9" r="3"/><path d="M2 20v-4a6 6 0 0 1 12 0v4M15 15a5 5 0 0 1 7 5"/>',"Individual or group care","Caregivers can manage separate conversations with several people."),
        ('<path d="M3 12l5 5L21 4M12 17l3 3 7-7"/>',"Confirm receipt","Acknowledge a message so the sender knows you received it.")
    ])
    st.subheader(tr("How to use VoiceBridge"))
    cards([
        ('<rect x="5" y="3" width="14" height="18" rx="3"/><path d="M9 8h6M9 12h6"/>',"1. Connect","Choose your role. Create a code and share it, or enter the code you received."),
        ('<path d="M3 5h12M9 3v2M5 5c0 6 4 9 9 11M13 5c0 6-4 9-9 11M14 21l4-10 4 10M16 17h4"/>',"2. Choose languages","Select your interface, spoken and receiving languages."),
        ('<rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6"/>',"3. Send a message","Type and send, or record, stop and send voice. Quick phrases are also available."),
        ('<path d="M3 9h4l5-5v16l-5-5H3zM16 8a6 6 0 0 1 0 8M19 5a10 10 0 0 1 0 14"/>',"4. Read, listen and reply","Read the translated message, play audio, acknowledge and respond.")
    ])
    st.caption(tr("Use a modern browser and allow microphone access for recording. Translation may be inaccurate. VoiceBridge is not an emergency or diagnostic service."))
if not st.session_state.get("access") and not st.query_params.get("join"):
    if st.checkbox("Show VoiceBridge help",value=False):
        show_guide()
if "access" not in st.session_state or st.query_params.get("join"):
    incoming_code=st.query_params.get("join","")
    st.query_params.clear()
    st.session_state.access=""
    if incoming_code:
        with db() as con:
            st.session_state.access,error=resolve_invite(con,incoming_code)
        if error:
            st.session_state.invite_error=error
with db() as con:
    staff=con.execute("SELECT id,name FROM groups WHERE token=?",(st.session_state.access,)).fetchone()
    resident=con.execute("SELECT id,gid,name FROM residents WHERE token=?",(st.session_state.access,)).fetchone()
if not staff and not resident:
    error=st.session_state.pop("invite_error","")
    if error:
        st.error(error)
    if st.session_state.access:
        st.warning("This invitation is no longer available. Ask your caregiver for a new one.")
        st.session_state.access=""
    st.subheader(tr("How can we help you?"))
    role=st.radio("Choose your role",["I need assistance","I'm a caregiver"],horizontal=False)
    if role=="I'm a caregiver":
        st.write("Create a code and share it with the person you want to help.")
        if st.button(tr("Create connection code"),type="primary",use_container_width=True):
            gid,key=token(),token()
            with db() as con:
                con.execute("INSERT INTO groups VALUES (?,?,?)",(gid,"Quick connection",key))
                con.execute("INSERT INTO residents (id,gid,name,token,expires) VALUES (?,?,?,?,?)",(token(),gid,"Assistance receiver",invite_code(con),int(time.time())+181))
            st.session_state.access=key
            st.rerun()
        st.caption("For multiple people, create a care group below.")
        with st.form("create"):
            name=st.text_input("Name of your care group",placeholder="Example: Home care")
            if st.form_submit_button("Create a care group",type="primary",use_container_width=True):
                if name.strip():
                    gid,key=token(),token()
                    with db() as con:
                        con.execute("INSERT INTO groups VALUES (?,?,?)",(gid,name.strip()[:80],key))
                    st.session_state.access=key
                    st.rerun()
                else:
                    st.warning("Please enter a group name.")
    else:
        st.write("Create a code to share with your helper, or enter a code they sent.")
        if st.button(tr("Create connection code"),type="primary",use_container_width=True):
            gid,staffkey,rid=token(),token(),token()
            with db() as con:
                reskey=invite_code(con)
                con.execute("INSERT INTO groups VALUES (?,?,?)",(gid,"Quick connection",staffkey))
                con.execute("INSERT INTO residents (id,gid,name,token,expires) VALUES (?,?,?,?,?)",(rid,gid,"Assistance receiver",reskey,0))
                code=invite_code(con)
                con.execute("INSERT INTO reverse_invites VALUES (?,?,?)",(code,gid,int(time.time())+181))
            st.session_state.access=reskey
            st.rerun()
    st.caption("Enter a shared code regardless of the role selected above. The code determines your conversation role.")
    with st.form("connect"):
        access=st.text_input(tr("Enter your connection code"),placeholder="Paste the code here")
        if st.form_submit_button(tr("Connect"),use_container_width=True):
            with db() as con:
                candidate,error=resolve_invite(con,access)
            if candidate:
                st.session_state.access=candidate
                st.rerun()
            else:
                st.error(error)
    st.caption("Connect from Android, iPhone, Windows or Mac using a modern browser. Microphone permission is needed for recording. No VoiceBridge installation required.")
    st.caption("For demonstration only. Not an emergency service.")
    st.stop()
if st.button(tr("Disconnect")):
    with db() as con:
        if st.session_state.get("active_rid"):
            con.execute("INSERT OR REPLACE INTO room_disconnects VALUES (?,?)",(st.session_state.active_rid,token()))
            con.execute("UPDATE residents SET expires=0 WHERE id=?",(st.session_state.active_rid,))
            con.execute("DELETE FROM reverse_invites WHERE gid=(SELECT gid FROM residents WHERE id=?)",(st.session_state.active_rid,))
            con.execute("DELETE FROM paired_rooms WHERE rid=?",(st.session_state.active_rid,))
            con.execute("DELETE FROM presence WHERE rid=?",(st.session_state.active_rid,))
    st.session_state.pop("generation_"+str(st.session_state.get("active_rid","")),None)
    st.session_state.access=""
    st.query_params.clear()
    st.rerun()
if staff:
    gid,name=staff
    with st.expander("Caregiver access code"):
        st.code(st.session_state.access)
    with st.expander("Manage care group"), st.form("add"):
        name=st.text_input("Name of the person you help")
        if st.form_submit_button("Add person",use_container_width=True) and name.strip():
            with db() as con:
                con.execute("INSERT INTO residents (id,gid,name,token,expires) VALUES (?,?,?,?,?)",(token(),gid,name.strip()[:80],invite_code(con),int(time.time())+181))
    with db() as con:
        people=con.execute("SELECT id,name,token,expires FROM residents WHERE gid=?",(gid,)).fetchall()
    if not people:
        st.info("Enter a name above and tap Add person to create their invitation.")
        st.stop()
    selected=people[0] if len(people)==1 else st.selectbox(tr("Who would you like to talk to?"),people,format_func=lambda x:x[1])
    rid,_,key,expires=selected
    with db() as con:
        already_paired=bool(con.execute("SELECT 1 FROM paired_rooms WHERE rid=?",(rid,)).fetchone())
    with st.expander("Your connection code — share with receiver",expanded=not already_paired):
        if st.button("Renew connection code (3 minutes)",use_container_width=True):
            with db() as con:
                con.execute("UPDATE residents SET expires=? WHERE id=? AND gid=?",(int(time.time())+181,rid,gid))
            st.rerun()
        st.write("Invitation expires 3 minutes after generation. Existing conversations remain active.")
        if already_paired:
            st.success(tr("Already connected. Invitation expiry does not end the conversation."))
        elif expires<=time.time():
            st.warning("Invitation expired. Generate a fresh invitation above.")
        else:
            st.caption("Invitation valid until "+time.strftime("%H:%M:%S UTC",time.gmtime(expires)))
        if expires>time.time():
            share_invite(key,"receiver")
        st.caption("Or enter this code on the assistance screen:")
        st.code(key,language=None)
        st.caption("Both devices must open the same server. For Docker on another device, use the host computer’s LAN address, not localhost. Share invitations privately.")
    sender="Caregiver"
else:
    rid,gid,name=resident
    sender="Resident"
    with db() as con:
        invitation=con.execute("SELECT code,expires FROM reverse_invites WHERE gid=? ORDER BY expires DESC LIMIT 1",(gid,)).fetchone()
    with db() as con:
        already_paired=bool(con.execute("SELECT 1 FROM paired_rooms WHERE rid=?",(rid,)).fetchone())
    if invitation:
        with st.expander("Connection invitation",expanded=not already_paired):
            with db() as con:
                already_paired=bool(con.execute("SELECT 1 FROM paired_rooms WHERE rid=?",(rid,)).fetchone())
            if already_paired:
                st.success(tr("Already connected. Invitation expiry does not end the conversation."))
            elif invitation[1]>time.time():
                st.code(invitation[0],language=None)
                share_invite(invitation[0],"giver")
                st.caption("Valid until "+time.strftime("%H:%M:%S UTC",time.gmtime(invitation[1])))
            else:
                st.warning("Connection code expired.")
            if st.button("Create fresh connection code",use_container_width=True):
                with db() as con:
                    con.execute("DELETE FROM reverse_invites WHERE gid=?",(gid,))
                    con.execute("INSERT INTO reverse_invites VALUES (?,?,?)",(invite_code(con),gid,int(time.time())+181))
                st.rerun()

st.session_state.active_rid=rid
generation_key="generation_"+rid
with db() as con:
    generation_row=con.execute("SELECT generation FROM room_disconnects WHERE rid=?",(rid,)).fetchone()
if generation_key not in st.session_state:
    st.session_state[generation_key]=generation_row[0] if generation_row else ""

@st.fragment(run_every=2)
def connection_status():
    now=int(time.time())
    with db() as con:
        generation_row=con.execute("SELECT generation FROM room_disconnects WHERE rid=?",(rid,)).fetchone()
        generation=generation_row[0] if generation_row else ""
        if generation!=st.session_state.get(generation_key,""):
            st.session_state.access=""
            st.session_state.pop(generation_key,None)
            st.session_state.invite_error="The other participant disconnected. Create a new connection."
            st.rerun()
        con.execute("INSERT OR REPLACE INTO presence VALUES (?,?,?)",(rid,sender,now))
        peer=con.execute("SELECT seen FROM presence WHERE rid=? AND role<>?",(rid,sender)).fetchone()
        # Pairing is committed when a valid invitation is accepted, not by heartbeat timing.
        paired=con.execute("SELECT 1 FROM paired_rooms WHERE rid=?",(rid,)).fetchone()
    if paired:
        if not st.session_state.get("pair_confirmed_"+rid):
            st.session_state["pair_confirmed_"+rid]=True
            st.rerun()
        st.success(tr("Device connected"))
        if not peer or now-peer[0]>=15:
            st.caption(tr("Other device temporarily offline."))
    else:
        st.info(tr("Waiting for the other device to join this conversation…"))
connection_status()
if st.session_state.pop("sent_"+rid,False):
    st.success(tr("Message saved and sent to the conversation."))

with st.expander(tr("Language and accessibility settings")):
    blind=st.checkbox(tr("Accessible mode — larger text and spoken guidance"))
    if blind:
        st.markdown("<style>.stApp p,.stApp label,.stApp button,.stApp textarea{font-size:1.35rem!important}</style>",unsafe_allow_html=True)
        speak(tr("Choose your language, enter or record a message, then press Send."),LANGUAGES[st.session_state.ui_language])
    preferred=st.selectbox(tr("Read and listen in your preferred language"),list(LANGUAGES),index=list(LANGUAGES).index(st.session_state.ui_language),key="preferred_language")
    target=LANGUAGES[preferred]
    source_language=LANGUAGES[st.selectbox(tr("Language you speak or type"),list(LANGUAGES),index=list(LANGUAGES).index(preferred),key="source_language")]
    allow_translation=st.checkbox(tr("Translate incoming messages automatically (sends text to external translation service)"),value=True)
    st.caption(tr("Translation ON: incoming messages are translated into your receiving language and playable audio is prepared. Translation OFF: original messages only. Online audio uses an external speech service. Use demo data only."))

@st.fragment(run_every=0.5)
def inbox_status():
    with db() as con:
        latest=tuple(con.execute("SELECT id,status FROM messages WHERE rid=? ORDER BY id DESC LIMIT 50",(rid,)).fetchall())
    if latest!=st.session_state.get("seen_"+rid,()):
        if st.session_state.get("auto_refresh",False):
            st.rerun()
        else:
            st.info("Conversation updated — tap Refresh conversation below.")
    else:
        st.caption("Listening for new messages…")

with st.sidebar.expander(tr("Test translation and audio")):
    samples={"en":"I need water.","ta":"எனக்கு தண்ணீர் வேண்டும்.","hi":"मुझे पानी चाहिए।","kn":"ನನಗೆ ನೀರು ಬೇಕು.","te":"నాకు నీళ్లు కావాలి."}
    test_source=LANGUAGES[st.selectbox(tr("Test spoken language"),list(LANGUAGES),key="test_source")]
    test_target=LANGUAGES[st.selectbox(tr("Test receiving language"),list(LANGUAGES),index=list(LANGUAGES).index(preferred),key="test_target")]
    sample=samples.get(test_source) or ui_translate("I need water.",test_source)
    st.write(sample)
    if st.button(tr("Test translation and audio"),key="run_language_test"):
        # Negative IDs isolate fixed, public test phrases from real messages.
        test_id=-100-list(LANGUAGES.values()).index(test_source)
        with st.spinner(tr("Testing translation and audio…")):
            result=translate_message(test_id,sample,test_target,test_source)
            sound=speech_audio(result,test_target) if result else None
        st.session_state["language_test_result"]=(test_source,test_target,result,sound)
    test_result=st.session_state.get("language_test_result")
    if test_result and test_result[:2]==(test_source,test_target):
        result,sound=test_result[2:]
        if result:
            st.success(tr("Translation returned"))
            st.write(result)
            if sound:
                st.success(tr("Audio generated — press play to verify"))
                st.audio(sound,format="audio/mp3")
            else:
                st.warning(tr("Online audio generation failed. Try device speech."))
                speak(result,test_target)
        else:
            st.error(tr("Translation failed. Please retry."))
def message_audio(mid,body,lang):
    audio_key="tts_audio_"+str(mid)+"_"+lang
    if audio_key not in st.session_state:
        st.session_state[audio_key]=speech_audio(body,lang)
    generated=st.session_state[audio_key]
    if generated:
        st.caption(tr("Listen to message"))
        st.audio(generated,format="audio/mp3")
    else:
        st.caption(tr("Online audio unavailable. Try device speech below."))
        speak(body,lang)
        if st.button(tr("Retry audio"),key="retry_audio_"+str(mid)+"_"+lang):
            st.session_state.pop(audio_key,None)
            st.rerun()

def conversation():
    with db() as con:
        rows=con.execute("SELECT id,sender,body,status,audio,source_lang FROM messages WHERE rid=? ORDER BY id DESC LIMIT 50",(rid,)).fetchall()
    st.session_state["seen_"+rid]=tuple((r[0],r[3]) for r in rows)
    for mid,who,body,status,audio,source_lang in reversed(rows):
        with st.chat_message("user" if who==sender else "assistant"):
            st.caption(tr("You") if who==sender else tr("Received"))
            if who==sender and status=="Acknowledged":
                st.caption(tr("Acknowledged"))
            if audio:
                st.caption(tr("Original voice recording"))
                st.audio(bytes(audio),format="audio/wav")
            if body:
                st.text(body)
                if who!=sender:
                    if allow_translation and source_lang!=target:
                        attempt="translated_"+str(mid)+"_"+target
                        if attempt not in st.session_state:
                            st.session_state[attempt]=translate_message(mid,body,target,source_lang)
                        translated=st.session_state[attempt]
                        if translated:
                            st.caption(tr("Translation")+" · "+preferred)
                            st.text(translated)
                            message_audio(mid,translated,target)
                        else:
                            st.warning(tr("Translation unavailable. Original message shown."))
                            if st.button(tr("Retry translation"),key="retry_"+str(mid)):
                                st.session_state.pop(attempt,None)
                                st.rerun()
                            if not audio and st.button(tr("Listen to message"),key="listen_original_"+str(mid)):
                                message_audio(mid,body,source_lang or "en")
                    elif not audio:
                        message_audio(mid,body,source_lang or "en")

            elif audio and who!=sender and allow_translation:
                st.warning(tr("No transcript available. Listen to the original recording."))
            if who!=sender and status=="New":
                if st.button(tr("Acknowledge"),key="ack"+str(mid)):
                    with db() as con:
                        con.execute("UPDATE messages SET status='Acknowledged' WHERE id=? AND rid=?",(mid,rid))
                    st.rerun()
st.divider()
st.subheader(tr("Send a message"))

with st.sidebar.expander(tr("Wispr Flow help (optional)")):
    st.write("1. Install and enable Wispr Flow on a supported device.\n\n2. Select the message box below.\n\n3. Activate Flow using your configured shortcut or supported keyboard.\n\n4. Finish dictating, review the text and tap Send message.")
    st.link_button("Get Wispr Flow","https://wisprflow.ai/")
    st.caption("VoiceBridge receives text through device-level dictation. No direct Wispr API connection is used. If Flow is unavailable, type or select a quick phrase.")
draft_key="draft_"+rid
if st.session_state.pop("clear_draft_"+rid,False):
    st.session_state[draft_key]=""
phrases=["I need water","I need food","Please help me","I feel unwell","I need the toilet","Thank you"] if resident else ["I am coming","How can I help?","Please wait","I understand"]
symbols={"I need water":"💧","I need food":"🍽️","Please help me":"🤝","I feel unwell":"🩹","I need the toilet":"🚻","Thank you":"🙏","I am coming":"🚶","How can I help?":"🤝","Please wait":"⏳","I understand":"✓"}
with st.expander(tr("Quick phrases")):
    for i,phrase in enumerate(phrases):
        if i%2==0:
            cols=st.columns(2)
        if cols[i%2].button(symbols.get(phrase,"")+" "+ui_translate(phrase,source_language),use_container_width=True):
            st.session_state[draft_key]=ui_translate(phrase,source_language)
            st.session_state["phrase_source_"+rid]="en" if st.session_state[draft_key]==phrase else source_language
if "pending_transcript_"+rid in st.session_state:
    st.session_state[draft_key]=st.session_state.pop("pending_transcript_"+rid)
mode=st.radio(tr("Message mode"),["Type","Speak"],format_func=tr,horizontal=True,label_visibility="collapsed",key="mode_"+rid)
body=""
recording=None
send_text=send_voice=False
if mode=="Type":
    body=st.text_area(tr("Type or dictate a message"),key=draft_key,max_chars=700,label_visibility="collapsed",placeholder=tr("Type or dictate a message"))
    send_text=st.button(tr("Send text"),type="primary",use_container_width=True,disabled=not body.strip())
else:
    recording=st.audio_input(tr("Tap microphone to speak"),key="record_"+rid+"_"+str(st.session_state.get("record_version_"+rid,0)))
    send_voice=st.button(tr("Send voice"),type="primary",use_container_width=True,disabled=not recording)
if send_text or send_voice:
    audio=recording.getvalue() if send_voice and recording else None
    if audio and len(audio)>2000000:
        st.error("Recording too large. Please record a shorter message (under about 60 seconds).")
        st.stop()
    outgoing=body.strip() if send_text else ""
    actual_source="en" if send_text and outgoing in phrases else source_language
    if audio and not outgoing:
        try:
            with st.spinner("Converting voice to text…"):
                outgoing=transcribe_local(audio,source_language)
        except Exception:
            st.warning("Speech recognition failed. Sending original audio.")
        if not outgoing:
            st.warning("No speech recognized. Sending original audio.")
    with db() as con:
        con.execute("INSERT INTO messages (rid,sender,body,audio,source_lang) VALUES (?,?,?,?,?)",(rid,sender,outgoing,audio,actual_source))
    st.session_state["sent_"+rid]=True
    if send_voice:
        st.session_state["record_version_"+rid]=st.session_state.get("record_version_"+rid,0)+1
    if send_text:
        st.session_state["clear_draft_"+rid]=True
    st.rerun()
with st.expander(tr("Conversation settings")):
    st.checkbox("Automatically refresh incoming messages (may interrupt playback)",key="auto_refresh",value=True)
st.divider()
st.subheader(tr("Conversation"))
@st.fragment(run_every=1 if st.session_state.get("auto_refresh",True) else None)
def live_conversation():
    st.button(tr("Refresh conversation"),use_container_width=True)
    conversation()
live_conversation()
st.sidebar.caption("Use demonstration data only. Share connection codes privately.")
st.sidebar.caption("Browser speech playback depends on device support. Automatic text translation uses an external experimental service. Recorded speech is transcribed locally when no transcript is provided. Local SQLite data may be lost on cloud restarts.")

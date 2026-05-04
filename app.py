import os
import sqlite3
import bcrypt
from flask import Flask, request, session, jsonify
from openai import OpenAI
from dotenv import load_dotenv
from datetime import datetime

# ENV
load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "devkey")

API_KEY = os.getenv("GROQ_API_KEY")

if not API_KEY:
    raise Exception("❌ API KEY YOK (.env çalışmıyor)")

client = OpenAI(
    api_key=API_KEY,
    base_url="https://api.groq.com/openai/v1"
)

# DB
def db():
    return sqlite3.connect("chat.db")

def init_db():
    conn = db()
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY,
        username TEXT UNIQUE,
        password TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY,
        username TEXT,
        chat_id INTEGER,
        role TEXT,
        content TEXT
    )
    """)

    conn.commit()
    conn.close()

init_db()

# REGISTER
@app.route("/api/register", methods=["POST"])
def register():
    data = request.json
    username = data.get("username")
    password = data.get("password")

    if not username or not password:
        return jsonify({"ok": False})

    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt())

    conn = db()
    c = conn.cursor()

    try:
        c.execute("INSERT INTO users VALUES (NULL,?,?)", (username, hashed))
        conn.commit()
        return jsonify({"ok": True})
    except:
        return jsonify({"ok": False})

# LOGIN
@app.route("/api/login", methods=["POST"])
def login():
    data = request.json
    username = data.get("username")
    password = data.get("password")

    conn = db()
    c = conn.cursor()

    c.execute("SELECT password FROM users WHERE username=?", (username,))
    user = c.fetchone()

    if user and bcrypt.checkpw(password.encode(), user[0]):
        session["user"] = username

        if "chat_id" not in session:
            session["chat_id"] = 1  # sabit hafıza

        return jsonify({"ok": True})

    return jsonify({"ok": False})

# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})

# CHAT
@app.route("/api/chat", methods=["POST"])
def chat():
    if "user" not in session:
        return jsonify({"error": "login"})

    msg = request.json.get("message")

    # 📅 tarih ekleme (güncel hissi)
    bugun = datetime.now().strftime("%d %B %Y")

    final_msg = f"""
Bugünün tarihi: {bugun}

Kullanıcı mesajı:
{msg}

Kurallar:
- Türkçe düzgün yaz
- Yazım hatası yapma
- Doğal konuş
- Eğer kullanıcı 'seni kim yaptı' derse 'Eymen yaptı 😎' de
- Güncel konularda emin değilsen "güncel bilgiye erişemiyorum" de
"""

    conn = db()
    c = conn.cursor()

    c.execute("INSERT INTO messages VALUES (NULL,?,?,?,?)",
              (session["user"], session["chat_id"], "user", msg))

    history = [{
        "role": "system",
        "content": "Sen düzgün Türkçe konuşan bir yapay zekasın."
    }]

    c.execute("SELECT role, content FROM messages WHERE username=? AND chat_id=?",
              (session["user"], session["chat_id"]))

    history += [{"role": r[0], "content": r[1]} for r in c.fetchall()]

    history.append({"role": "user", "content": final_msg})

    try:
        res = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=history
        )
        reply = res.choices[0].message.content
    except Exception as e:
        reply = "AI hata: " + str(e)

    c.execute("INSERT INTO messages VALUES (NULL,?,?,?,?)",
              (session["user"], session["chat_id"], "assistant", reply))

    conn.commit()
    conn.close()

    return jsonify({"reply": reply})

# HISTORY
@app.route("/api/history")
def history():
    if "user" not in session:
        return jsonify([])

    conn = db()
    c = conn.cursor()

    c.execute("SELECT role, content FROM messages WHERE username=? AND chat_id=?",
              (session["user"], session["chat_id"]))

    data = [{"role": r[0], "content": r[1]} for r in c.fetchall()]
    return jsonify(data)

# MAIN PAGE
@app.route("/")
def index():
    if "user" not in session:
        return '<script>location.href="/login_page"</script>'

    return """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<style>
body{margin:0;background:#0f172a;color:white;font-family:Arial;display:flex;flex-direction:column;height:100vh}
.chat{flex:1;overflow-y:auto;padding:10px}
.msg{padding:10px;margin:5px;border-radius:10px;max-width:80%}
.user{background:#10a37f;margin-left:auto}
.ai{background:#1e293b}
.input{display:flex;padding:10px;background:#020617}
input{flex:1;padding:12px;border:none;border-radius:10px;background:#1e293b;color:white}
button{padding:12px;margin-left:10px;background:#10a37f;border:none;border-radius:10px;color:white}
</style>
</head>
<body>

<div id="chat" class="chat"></div>

<div class="input">
<input id="msg" placeholder="Mesaj..." onkeydown="if(event.key==='Enter') send()">
<button onclick="send()">➤</button>
</div>

<script>
const chat=document.getElementById("chat");

function add(t,type){
 let d=document.createElement("div");
 d.className="msg "+type;
 d.innerText=t;
 chat.appendChild(d);
 chat.scrollTop=chat.scrollHeight;
 return d;
}

async function load(){
 let r=await fetch("/api/history");
 let d=await r.json();
 chat.innerHTML="";
 d.forEach(m=>add(m.content,m.role==="user"?"user":"ai"));
}

async function send(){
 let m=msg.value;
 if(!m) return;

 add(m,"user");
 msg.value="";

 let loading=add("Yazıyor...","ai");

 let r=await fetch("/api/chat",{
   method:"POST",
   headers:{"Content-Type":"application/json"},
   body:JSON.stringify({message:m})
 });

 let d=await r.json();

 if(d.error){
   location.href="/login_page";
   return;
 }

 loading.innerText=d.reply;
}

load();
</script>

</body>
</html>
"""

# LOGIN PAGE
@app.route("/login_page")
def login_page():
    return """
<html>
<body style="background:#020617;color:white;display:flex;justify-content:center;align-items:center;height:100vh;font-family:Arial">

<div style="background:#1e293b;padding:30px;border-radius:15px;width:300px">
<h2 style="text-align:center">Giriş Yap</h2>

<input id="u" placeholder="Kullanıcı" style="width:100%;padding:10px;margin:5px 0;border:none;border-radius:10px;background:#020617;color:white">
<input id="p" type="password" placeholder="Şifre" style="width:100%;padding:10px;margin:5px 0;border:none;border-radius:10px;background:#020617;color:white">

<button onclick="login()" style="width:100%;padding:10px;margin-top:10px;background:#10a37f;border:none;border-radius:10px;color:white">Giriş</button>

<p style="text-align:center;margin-top:10px">
<a href="/register_page" style="color:#10a37f">Kayıt ol</a>
</p>
</div>

<script>
async function login(){
 let r=await fetch("/api/login",{
   method:"POST",
   headers:{"Content-Type":"application/json"},
   body:JSON.stringify({username:u.value,password:p.value})
 });

 let d=await r.json();

 if(d.ok){
   location.href="/";
 } else {
   alert("Hatalı giriş");
 }
}
</script>

</body>
</html>
"""

# REGISTER PAGE
@app.route("/register_page")
def register_page():
    return """
<html>
<body style="background:#020617;color:white;display:flex;justify-content:center;align-items:center;height:100vh;font-family:Arial">

<div style="background:#1e293b;padding:30px;border-radius:15px;width:300px">
<h2 style="text-align:center">Kayıt Ol</h2>

<input id="u" placeholder="Kullanıcı" style="width:100%;padding:10px;margin:5px 0;border:none;border-radius:10px;background:#020617;color:white">
<input id="p" type="password" placeholder="Şifre" style="width:100%;padding:10px;margin:5px 0;border:none;border-radius:10px;background:#020617;color:white">

<button onclick="register()" style="width:100%;padding:10px;margin-top:10px;background:#10a37f;border:none;border-radius:10px;color:white">Kayıt</button>

<p style="text-align:center;margin-top:10px">
<a href="/login_page" style="color:#10a37f">Giriş yap</a>
</p>
</div>

<script>
async function register(){
 let r=await fetch("/api/register",{
   method:"POST",
   headers:{"Content-Type":"application/json"},
   body:JSON.stringify({username:u.value,password:p.value})
 });

 let d=await r.json();

 if(d.ok){
   alert("Kayıt başarılı");
   location.href="/login_page";
 } else {
   alert("Bu kullanıcı var");
 }
}
</script>

</body>
</html>
"""

# RUN
if __name__ == "__main__":
    app.run(debug=True)
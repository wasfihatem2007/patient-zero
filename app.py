import difflib, io, json, re, sqlite3, uuid
from contextlib import contextmanager
from urllib.parse import quote
import qrcode
import streamlit as st

st.set_page_config(page_title="Patient Zero", page_icon="🦠")
APP_URL = st.secrets.get("APP_URL", "http://localhost:8501").rstrip("/")
ADMIN = st.secrets.get("ADMIN_PASSWORD", "")
PRIOR = [0.30, 0.08, 0.01]  # common, medium, rare

# Each question: committee, prompt, [common, medium, rare]. "/" separates other spellings.
Q = [
 ("SCOME", "Name an instrument a doctor uses", [
  "stethoscope/سماعة/سماعة طبية, thermometer/ميزان حرارة, syringe/ابرة/حقنة, scalpel/مشرط, sphygmomanometer/blood pressure cuff/جهاز ضغط",
  "otoscope, reflex hammer/مطرقة, pulse oximeter/oximeter, forceps/ملقط, ophthalmoscope, scissors/مقص, tongue depressor, defibrillator, ecg/ekg/electrocardiograph",
  "tuning fork, speculum, laryngoscope, endoscope, retractor, dermatoscope, needle holder, catheter, glucometer, trocar, colonoscope, bronchoscope, clamp, curette, penlight, snellen chart"]),
 ("SCOPE", "Name a country you'd do a clinical rotation in", [
  "germany/المانيا, usa/america/united states/امريكا, uk/united kingdom/england/britain/بريطانيا, turkey/turkiye/تركيا, japan/اليابان",
  "canada/كندا, france/فرنسا, italy/ايطاليا, spain/اسبانيا, egypt/مصر, saudi arabia/السعودية, switzerland/سويسرا, sweden/السويد, austria/النمسا, australia/استراليا, jordan/الاردن",
  "brazil, mexico, netherlands, belgium, poland, portugal, greece, norway, denmark, finland, iceland, ireland, czech republic/czechia, hungary, romania, russia, china, south korea/korea, india, indonesia, malaysia, thailand, vietnam, philippines, taiwan, morocco, tunisia, algeria, lebanon, oman, qatar, kuwait, uae, palestine/فلسطين, rwanda, kenya, ghana, tanzania, south africa, peru, chile, argentina, colombia, ecuador, bolivia, cuba, croatia, serbia, slovenia, slovakia, estonia, latvia, lithuania, malta, new zealand, nepal, pakistan"]),
 ("SCORE", "Name a famous scientist", [
  "einstein/albert einstein/اينشتاين, newton/isaac newton/نيوتن, ibn sina/avicenna/ابن سينا, marie curie/curie/ماري كوري, darwin/charles darwin",
  "pasteur/louis pasteur, tesla/nikola tesla, hawking/stephen hawking, galileo, fleming/alexander fleming, ibn al haytham/ابن الهيثم, al zahrawi/الزهراوي, mendel, al razi/rhazes/الرازي",
  "ibn al nafis/ابن النفيس, al khwarizmi/الخوارزمي, jabir ibn hayyan/جابر بن حيان, al biruni/البيروني, rosalind franklin, watson, crick, edward jenner/jenner, koch/robert koch, lister, vesalius, william harvey, hippocrates, galen, turing, faraday, maxwell, bohr, feynman, dalton, mendeleev, lavoisier, pavlov, freud, ramon y cajal/cajal, frederick banting/banting, jonas salk/salk, semmelweis, katalin kariko, jennifer doudna, ahmed zewail/احمد زويل"]),
 ("SCOPH", "Name a disease you can prevent", [
  "diabetes/type 2 diabetes/السكري, covid/covid19/كورونا, influenza/flu/انفلونزا, hypertension/ضغط, measles/الحصبة",
  "polio/شلل الاطفال, tuberculosis/tb/السل, malaria/الملاريا, cholera/الكوليرا, obesity/السمنة, tetanus, hepatitis b, lung cancer, heart disease, stroke",
  "rabies, smallpox, rubella, mumps, diphtheria, pertussis/whooping cough, chickenpox/varicella, typhoid, hepatitis a, hepatitis c, hiv/aids, cervical cancer, meningitis, pneumonia, scurvy, rickets, anemia, goiter, dengue, rotavirus, shingles, yellow fever, leishmaniasis, osteoporosis, skin cancer, colon cancer, cavities, beriberi, pellagra, copd"]),
 ("SCORA", "Name an infection that can be sexually transmitted", [
  "hiv/aids/ايدز/الايدز, syphilis/الزهري, gonorrhea/gonorrhoea/السيلان, herpes/hsv/هربس",
  "chlamydia/كلاميديا, hpv/human papillomavirus, hepatitis b/hbv",
  "trichomoniasis/trichomonas, chancroid, hepatitis c, hepatitis a, mycoplasma genitalium, ureaplasma, pubic lice, scabies, molluscum contagiosum, lymphogranuloma venereum, granuloma inguinale/donovanosis, htlv, zika, mpox/monkeypox, cytomegalovirus/cmv"]),
 ("SCORP", "Name a basic human right", [
  "life/right to life/الحياة, education/التعليم, health/healthcare/الصحة, freedom/liberty/الحرية, speech/freedom of speech/free speech/expression/حرية التعبير",
  "food/الغذاء, water/clean water/الماء, shelter/housing/السكن, equality/المساواة, safety/security/الامان, religion/freedom of religion/حرية الدين, work/العمل, privacy/الخصوصية",
  "fair trial, vote/voting, nationality, asylum, dignity/الكرامة, marriage, property, movement/freedom of movement, assembly, association, rest/leisure, thought, justice/العدالة, no torture/freedom from torture, no slavery/freedom from slavery, presumption of innocence, social security, culture, development, clean environment"]),
]

def norm(s):
    s = s.lower().translate(str.maketrans("أإآةى", "اااهي"))
    s = re.sub(r"[\u064B-\u0652]", "", s)
    return re.sub(r"[^a-z0-9\u0621-\u064A]", "", s)

BANK = [{} for _ in Q]
for i, (_, _, tiers) in enumerate(Q):
    for t, group in enumerate(tiers):
        for item in group.split(", "):
            names = item.split("/")
            for n in names:
                BANK[i][norm(n)] = (names[0], PRIOR[t])

@contextmanager
def db():
    c = sqlite3.connect("game.db", timeout=15)
    try:
        with c:
            yield c
    finally:
        c.close()

with db() as c:
    c.executescript("""
    create table if not exists players(code text primary key, name text unique, ref text);
    create table if not exists given(code text, q int, canon text, pts int, primary key(code,q));
    create table if not exists extra(q int, alias text, canon text);
    """)

def match(q, text):
    bank = dict(BANK[q])
    with db() as c:
        for alias, canon in c.execute("select alias,canon from extra where q=?", (q,)):
            bank[alias] = (canon, 0.01)
    key = norm(text)
    if key not in bank and len(key) >= 6:
        close = difflib.get_close_matches(key, bank, 1, 0.85)
        key = close[0] if close else key
    return bank.get(key)

def save(code, q, canon, prior):
    with db() as c:
        pts = 0
        if canon:
            count = "select count(*) from given where q=? and canon"
            same = c.execute(count + "=?", (q, canon)).fetchone()[0]
            total = c.execute(count + "!=''", (q,)).fetchone()[0]
            p = (same + 20 * prior) / (total + 20)
            pts = 10 if p >= .20 else 30 if p >= .08 else 60 if p >= .03 else 100
        c.execute("insert or ignore into given values(?,?,?,?)", (code, q, canon, pts))

def qr(url):
    buf = io.BytesIO()
    qrcode.make(url).save(buf, format="PNG")
    return buf.getvalue()

def ranking():
    with db() as c:
        done = c.execute("""select p.code, p.name, p.ref, sum(g.pts) from players p
            join given g on g.code=p.code group by p.code having count(*)=?""", (len(Q),)).fetchall()
    spread = {}
    for _, _, ref, _ in done:
        spread[ref] = spread.get(ref, 0) + 1
    return done, spread

@st.fragment(run_every=10)
def board():
    done, spread = ranking()
    st.metric("Players", len(done))
    left, right = st.columns(2)
    left.subheader("Rarest minds")
    left.table([{"Name": n, "Score": s} for _, n, _, s in sorted(done, key=lambda r: -r[3])[:10]])
    right.subheader("Super-spreaders")
    top = sorted(done, key=lambda r: -spread.get(r[0], 0))[:10]
    right.table([{"Name": r[1], "Infected": spread[r[0]]} for r in top if r[0] in spread])
    st.subheader("Outbreak tree")
    names = {r[0]: r[1] for r in done}
    dot = "digraph{rankdir=LR;node[style=filled,fillcolor=salmon];"
    for code, name, ref, _ in done[-150:]:
        dot += f'"{code}"[label={json.dumps(name, ensure_ascii=False)}];'
        if ref in names:
            dot += f'"{ref}"[label={json.dumps(names[ref], ensure_ascii=False)}];"{ref}"->"{code}";'
    st.graphviz_chart(dot + "}")

def admin():
    pw = st.text_input("Admin password", type="password")
    if not ADMIN or pw != ADMIN:
        return
    name = st.text_input("Delete player (exact nickname)")
    if st.button("Delete player") and name:
        with db() as c:
            c.execute("delete from given where code in (select code from players where name=?)", (name,))
            c.execute("delete from players where name=?", (name,))
        st.success("Deleted")
    q = st.selectbox("Question", range(len(Q)), format_func=lambda i: Q[i][1])
    word = st.text_input("Accept this answer too")
    if st.button("Add answer") and norm(word):
        with db() as c:
            c.execute("insert into extra values(?,?,?)", (q, norm(word), word.strip().lower()))
        st.success("Added")
    if st.checkbox("I want to erase all players") and st.button("Reset game"):
        with db() as c:
            c.execute("delete from players")
            c.execute("delete from given")
        st.success("Game reset")

def play():
    st.title("🦠 Patient Zero")
    st.caption("Be the rarest. Infect the rest.")
    code = st.query_params.get("me")
    with db() as c:
        me = c.execute("select name from players where code=?", (code,)).fetchone()
    if not me:
        st.write("Six questions. The rarer your answer, the more points you get.")
        with st.form("join"):
            name = st.text_input("Nickname", max_chars=16).strip()
            if st.form_submit_button("Start"):
                if not re.fullmatch(r"[\w ]{2,16}", name):
                    st.warning("Use 2 to 16 letters or numbers.")
                    return
                code = uuid.uuid4().hex[:8]
                try:
                    with db() as c:
                        c.execute("insert into players values(?,?,?)", (code, name, st.query_params.get("ref", "")))
                except sqlite3.IntegrityError:
                    st.warning("That nickname is taken.")
                    return
                st.query_params["me"] = code
                st.rerun()
        return
    with db() as c:
        rows = c.execute("select q,canon,pts from given where code=? order by q", (code,)).fetchall()
    if rows:
        _, canon, pts = rows[-1]
        st.info(f"Last answer: {canon or 'skipped'} (+{pts})")
    i = len(rows)
    if i < len(Q):
        st.progress(i / len(Q))
        st.subheader(Q[i][1])
        with st.form(f"q{i}", clear_on_submit=True):
            text = st.text_input("Your answer (English or Arabic)", key=f"a{i}")
            send = st.form_submit_button("Submit", type="primary")
            skip = st.form_submit_button("Skip (0 points)")
        if skip:
            save(code, i, "", 0)
            st.rerun()
        if send:
            found = match(i, text)
            if found:
                save(code, i, *found)
                st.rerun()
            st.warning("Not on our list. Check the spelling or try another.")
        return
    total = sum(r[2] for r in rows)
    best = Q[max(rows, key=lambda r: r[2])[0]][0]
    st.header(f"You scored {total}")
    st.success(f"Your best round was {best}. Go visit their table.")
    link = f"{APP_URL}/?ref={code}"
    squares = "".join({0: "⬛", 10: "🟦", 30: "🟩", 60: "🟨", 100: "🟪"}[r[2]] for r in rows)
    msg = f"🦠 Patient Zero: {total} points {squares}\nCan you beat me? {link}"
    st.link_button("Share on WhatsApp", "https://wa.me/?text=" + quote(msg))
    st.write("Or let a friend scan this and get infected:")
    st.image(qr(link), width=260)

page = st.query_params.get("page")
if page == "board":
    board()
    st.image(qr(APP_URL), width=300, caption="Scan to play")
elif page == "admin":
    admin()
else:
    play()

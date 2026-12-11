import random
import string
import urllib.parse

import streamlit as st
from openai import OpenAI

st.set_page_config(page_title="Cricket Scorer", page_icon="🏏")


# ---------- Shared in-memory store (visible to every viewer of the app) ----------
@st.cache_resource
def store():
    return {}


MATCHES = store()


# ---------- Scoring logic (everything is derived from the ball-by-ball events) ----------
def stats(inn):
    ev = inn["events"]
    return (
        sum(e["runs"] for e in ev),
        sum(e["w"] for e in ev),
        sum(e["legal"] for e in ev),
    )


def overs_str(balls):
    return f"{balls // 6}.{balls % 6}"


def inn_over(m, i):
    runs, wkts, balls = stats(m["innings"][i])
    if wkts >= 10 or balls >= m["overs"] * 6:
        return True
    if i == 1 and runs > stats(m["innings"][0])[0]:
        return True
    return False


def result(m):
    if m["cur"] == 1 and inn_over(m, 1):
        r1 = stats(m["innings"][0])[0]
        r2, w2, _ = stats(m["innings"][1])
        if r2 > r1:
            return f"{m['innings'][1]['bat']} won by {10 - w2} wickets"
        if r2 < r1:
            return f"{m['innings'][0]['bat']} won by {r1 - r2} runs"
        return "Match tied"
    return None


def add_ball(code, label, runs, legal, w=0):
    m = MATCHES[code]
    m["innings"][m["cur"]]["events"].append(
        {"l": label, "runs": runs, "legal": legal, "w": w}
    )


def undo(code):
    m = MATCHES[code]
    ev = m["innings"][m["cur"]]["events"]
    if ev:
        ev.pop()


def next_innings(code):
    MATCHES[code]["cur"] = 1


# ---------- Grok commentary ----------
def grok_summary(m):
    lines = []
    for i in range(m["cur"] + 1):
        inn = m["innings"][i]
        r, w, b = stats(inn)
        balls = " ".join(e["l"] for e in inn["events"])
        lines.append(f"{inn['bat']}: {r}/{w} in {overs_str(b)} overs. Balls: {balls}")
    client = OpenAI(api_key=st.secrets["XAI_API_KEY"], base_url="https://api.x.ai/v1")
    resp = client.chat.completions.create(
        model=st.secrets.get("XAI_MODEL", "grok-4"),
        messages=[
            {
                "role": "system",
                "content": "You are a fun cricket commentator. Write a short, lively "
                "match summary (max 120 words) using only the data given.",
            },
            {"role": "user", "content": "\n".join(lines)},
        ],
    )
    return resp.choices[0].message.content


# ---------- UI pieces ----------
@st.fragment(run_every=5)
def scoreboard(code):
    m = MATCHES[code]
    st.subheader(f"{m['teams'][0]} vs {m['teams'][1]}  ({m['overs']} overs)")
    for i in range(m["cur"] + 1):
        inn = m["innings"][i]
        r, w, b = stats(inn)
        st.metric(f"{inn['bat']} - innings {i + 1}", f"{r}/{w}", f"{overs_str(b)} overs")
        st.caption("This over / recent: " + " ".join(e["l"] for e in inn["events"][-12:]))
    if m["cur"] == 1:
        target = stats(m["innings"][0])[0] + 1
        r2, _, b2 = stats(m["innings"][1])
        left = m["overs"] * 6 - b2
        st.info(f"Target {target}. Need {max(target - r2, 0)} from {left} balls.")
    res = result(m)
    if res:
        st.success(res)


def scorer_controls(code):
    m = MATCHES[code]
    if result(m):
        return
    if inn_over(m, m["cur"]):
        if m["cur"] == 0:
            st.button("Start 2nd innings", on_click=next_innings, args=(code,))
        return

    st.markdown("**Runs off the bat**")
    cols = st.columns(6)
    for c, r in zip(cols, [0, 1, 2, 3, 4, 6]):
        c.button(str(r), key=f"r{r}", on_click=add_ball, args=(code, str(r), r, 1))

    x = st.selectbox("Extra runs (for wide / no-ball / bye / leg-bye)", [0, 1, 2, 3, 4], index=0)
    cols = st.columns(5)
    cols[0].button("Wide", on_click=add_ball, args=(code, f"Wd{x or ''}", 1 + x, 0))
    cols[1].button("No-ball", on_click=add_ball, args=(code, f"Nb{x or ''}", 1 + x, 0))
    cols[2].button("Bye", on_click=add_ball, args=(code, f"B{x}", x, 1))
    cols[3].button("Leg-bye", on_click=add_ball, args=(code, f"Lb{x}", x, 1))
    cols[4].button("WICKET", on_click=add_ball, args=(code, "W", 0, 1, 1))
    st.button("↩ Undo last ball", on_click=undo, args=(code,))


def share_box(code):
    base = st.secrets.get("APP_URL", "https://YOUR-APP.streamlit.app")
    link = f"{base}/?m={code}"
    st.write("Share this link with friends:")
    st.code(link)
    wa = "https://wa.me/?text=" + urllib.parse.quote(f"Follow our cricket match live: {link}")
    st.link_button("Share on WhatsApp", wa)


# ---------- Page flow ----------
code = st.query_params.get("m", "").upper()

if code and code in MATCHES:
    m = MATCHES[code]
    st.title("🏏 Live Cricket Score")
    scoreboard(code)

    auth_key = f"auth_{code}"
    if not st.session_state.get(auth_key):
        with st.expander("Scorer login"):
            pin = st.text_input("PIN", type="password")
            if st.button("Unlock"):
                if pin == m["pin"]:
                    st.session_state[auth_key] = True
                    st.rerun()
                else:
                    st.error("Wrong PIN")
    else:
        st.divider()
        scorer_controls(code)
        st.divider()
        share_box(code)
        if st.button("✨ Grok match summary"):
            with st.spinner("Asking Grok..."):
                try:
                    st.write(grok_summary(m))
                except Exception as e:
                    st.error(f"Grok error: {e}")
else:
    st.title("🏏 Cricket Scorer")
    if code:
        st.warning("Match not found (it may have expired). Create a new one.")
    with st.form("new"):
        a = st.text_input("Team A", "Team A")
        b = st.text_input("Team B", "Team B")
        overs = st.number_input("Overs per innings", 1, 50, 10)
        pin = st.text_input("Scorer PIN (only you know this)", type="password")
        go = st.form_submit_button("Start match")
    if go and pin:
        new_code = "".join(random.choices(string.ascii_uppercase + string.digits, k=5))
        MATCHES[new_code] = {
            "teams": [a, b],
            "overs": int(overs),
            "pin": pin,
            "cur": 0,
            "innings": [{"bat": a, "events": []}, {"bat": b, "events": []}],
        }
        st.session_state[f"auth_{new_code}"] = True
        st.query_params["m"] = new_code
        st.rerun()

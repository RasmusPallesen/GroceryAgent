"""
Dagligvare Tilbuds-Agent — Streamlit
=====================================
Deploy to https://share.streamlit.io/

requirements.txt:
    streamlit
    anthropic
    requests
"""

import json
import requests
import streamlit as st
from anthropic import Anthropic

# ── Page config ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Tilbuds-Agent 🥬",
    page_icon="🥬",
    layout="centered",
)

# ── Mobile-friendly CSS ──────────────────────────────────────────────────────
st.markdown("""
<style>
/* Chat bubbles */
.bubble-user {
    background: #1e3d1e;
    border: 1px solid #3a6a3a;
    border-radius: 16px 4px 16px 16px;
    padding: 10px 14px;
    margin: 4px 0 4px 15%;
    color: #d4e8d4;
    font-size: 15px;
    line-height: 1.6;
}
.bubble-agent {
    background: #141f14;
    border: 1px solid #243324;
    border-radius: 4px 16px 16px 16px;
    padding: 10px 14px;
    margin: 4px 15% 4px 0;
    color: #d4e8d4;
    font-size: 15px;
    line-height: 1.6;
}
.tool-badge {
    display: inline-block;
    background: #1a2a1a;
    border: 1px solid #2d4a2d;
    border-radius: 6px;
    padding: 2px 10px;
    font-size: 12px;
    color: #6fcf6f;
    font-family: monospace;
    margin: 2px 0;
}
/* Tighten Streamlit default padding on mobile */
.block-container { padding-top: 1rem; padding-bottom: 0; }
/* Hide Streamlit branding */
#MainMenu, footer { visibility: hidden; }
</style>
""", unsafe_allow_html=True)

# ── Tjek API ─────────────────────────────────────────────────────────────────
TJEK_BASE = "https://api.etilbudsavis.dk/v2"

def search_grocery_deals(query: str, limit: int = 8) -> list:
    params = {
        "r_lat": 55.6761, "r_lng": 12.5683, "r_radius": 100_000,
        "r_locale": "da_DK", "api_av": "0.3.0",
        "query": query, "offset": 0, "limit": limit,
    }
    resp = requests.get(f"{TJEK_BASE}/offers/search", params=params, timeout=10)
    resp.raise_for_status()
    return [_fmt(o) for o in resp.json()]

def list_stores() -> list:
    resp = requests.get(f"{TJEK_BASE}/dealers", params={"r_locale": "da_DK", "limit": 100}, timeout=10)
    resp.raise_for_status()
    return [{"id": d["id"], "name": d["name"]} for d in resp.json()]

def _fmt(o: dict) -> dict:
    price = o.get("pricing", {}).get("price")
    currency = o.get("pricing", {}).get("currency", "DKK")
    qty = o.get("quantity", {})
    size = qty.get("size", {}).get("from")
    unit = qty.get("unit", {}).get("symbol", "")
    unit_price = f"{price/size:.2f} {currency}/{unit}" if price and size and size > 0 else None
    return {
        "name": o.get("heading", ""),
        "price": f"{price} {currency}" if price else None,
        "unit_price": unit_price,
        "store": o.get("branding", {}).get("name", ""),
        "valid_until": (o.get("run_till") or "")[:10],
        "size": f"{size} {unit}" if size else None,
    }

def execute_tool(name: str, inputs: dict) -> str:
    if name == "search_grocery_deals":
        return json.dumps(search_grocery_deals(inputs["query"], inputs.get("limit", 8)), ensure_ascii=False)
    if name == "list_stores":
        return json.dumps(list_stores(), ensure_ascii=False)
    return json.dumps({"error": f"Unknown tool: {name}"})

# ── Tools schema ─────────────────────────────────────────────────────────────
TOOLS = [
    {
        "name": "search_grocery_deals",
        "description": "Search current grocery discount offers in Danish supermarkets.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Grocery item in Danish, e.g. 'hakket oksekød'"},
                "limit": {"type": "integer", "description": "Max results (default 8)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_stores",
        "description": "List all Danish grocery chains in the database.",
        "input_schema": {"type": "object", "properties": {}},
    },
]

SYSTEM = """Du er en dansk dagligvare-rabat agent. Du hjælper brugere med at finde \
de bedste tilbud i danske supermarkeder via live data fra etilbudsavis.dk.

- Søg altid på dansk (fx "hakket oksekød" ikke "ground beef")
- Sammenlign priser og fremhæv den billigste mulighed
- Nævn pris pr. enhed (kr/kg) når det giver mening
- Nævn udløbsdato for tilbuddet
- Vær kortfattet og præcis
Svar altid på dansk."""

# ── Session state ─────────────────────────────────────────────────────────────
if "history" not in st.session_state:
    st.session_state.history = []          # Claude message history
if "display" not in st.session_state:
    st.session_state.display = []          # {role, text, tools=[]}

# ── API key ───────────────────────────────────────────────────────────────────
api_key = st.secrets.get("ANTHROPIC_API_KEY", "")
if not api_key:
    with st.sidebar:
        api_key = st.text_input("Anthropic API-nøgle", type="password")
    if not api_key:
        st.info("Indtast din Anthropic API-nøgle i sidebjælken for at starte.")
        st.stop()

client = Anthropic(api_key=api_key)

# ── Header ────────────────────────────────────────────────────────────────────
st.markdown("## 🥬 Tilbuds-Agent")
st.caption("Live tilbud fra Netto · REMA · Meny · Lidl · Bilka + mere")
st.divider()

# ── Render chat history ───────────────────────────────────────────────────────
for msg in st.session_state.display:
    if msg["role"] == "user":
        st.markdown(f'<div class="bubble-user">{msg["text"]}</div>', unsafe_allow_html=True)
    else:
        for tool in msg.get("tools", []):
            label = f"🔍 Søger \"{tool['input'].get('query', '')}\"" if tool["name"] == "search_grocery_deals" else "📋 Henter butiksliste"
            st.markdown(f'<div class="tool-badge">● {label}</div>', unsafe_allow_html=True)
        if msg["text"]:
            st.markdown(f'<div class="bubble-agent">{msg["text"]}</div>', unsafe_allow_html=True)

# ── Suggestions (first visit) ─────────────────────────────────────────────────
if not st.session_state.display:
    suggestions = [
        "Hvad er det billigste hakket oksekød?",
        "Find tilbud på kylling",
        "Sammenlign mælkepriser",
        "Laks på tilbud?",
    ]
    cols = st.columns(2)
    for i, s in enumerate(suggestions):
        if cols[i % 2].button(s, use_container_width=True):
            st.session_state._pending = s
            st.rerun()

# ── Agent runner ──────────────────────────────────────────────────────────────
def run_agent(user_message: str):
    st.session_state.history.append({"role": "user", "content": user_message})
    st.session_state.display.append({"role": "user", "text": user_message})

    tools_used = []
    placeholder_idx = len(st.session_state.display)
    st.session_state.display.append({"role": "assistant", "text": "", "tools": []})

    for _ in range(5):
        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1024,
            system=SYSTEM,
            tools=TOOLS,
            messages=st.session_state.history,
        )
        st.session_state.history.append({"role": "assistant", "content": response.content})

        if response.stop_reason != "tool_use":
            text = "".join(b.text for b in response.content if b.type == "text")
            st.session_state.display[placeholder_idx] = {
                "role": "assistant", "text": text, "tools": tools_used,
            }
            return

        tool_results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            tools_used.append({"name": block.name, "input": block.input})
            st.session_state.display[placeholder_idx]["tools"] = list(tools_used)
            result = execute_tool(block.name, block.input)
            tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": result})

        st.session_state.history.append({"role": "user", "content": tool_results})

    st.session_state.display[placeholder_idx]["text"] = "Fejl: for mange tool-kald."

# ── Handle pending suggestion click ──────────────────────────────────────────
if "_pending" in st.session_state:
    msg = st.session_state.pop("_pending")
    run_agent(msg)
    st.rerun()

# ── Chat input ────────────────────────────────────────────────────────────────
st.divider()
col1, col2 = st.columns([5, 1])
with col1:
    user_input = st.chat_input("Spørg om tilbud... (fx 'oksekød', 'laks', 'mælk')")

if user_input:
    run_agent(user_input)
    st.rerun()

# ── Reset button ──────────────────────────────────────────────────────────────
if st.session_state.display:
    if st.sidebar.button("🗑 Ny samtale", use_container_width=True):
        st.session_state.history = []
        st.session_state.display = []
        st.rerun()

"""
Grocery Discount Agent
======================
A conversational agent that finds the best grocery deals in Danish
supermarkets using the Tjek/eTilbudsavis API and Claude as the brain.

Install:
    pip install anthropic requests

Run:
    python grocery_agent.py
"""

import json
import os
import requests
from anthropic import Anthropic

# ── Config ─────────────────────────────────────────────────────────────────

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")  # or hardcode for testing
TJEK_BASE = "https://api.etilbudsavis.dk/v2"

# Copenhagen coordinates — change to your location
DEFAULT_LAT = 55.6761
DEFAULT_LNG = 12.5683
DEFAULT_RADIUS = 100_000  # metres (~100 km, covers all of DK)

SYSTEM_PROMPT = """Du er en dansk dagligvare-rabat agent. Du hjælper brugere med at finde \
de bedste tilbud i danske supermarkeder.

Du har adgang til live tilbudsdata fra etilbudsavis.dk via dine værktøjer.

Når du søger efter tilbud:
- Søg altid på dansk (fx "hakket oksekød" ikke "ground beef")
- Sammenlign priser og fremhæv den billigste mulighed
- Nævn pris pr. enhed (kr/kg) når det giver mening
- Nævn udløbsdato for tilbuddet
- Vær kortfattet og præcis

Svar altid på dansk."""

# ── Tjek API ────────────────────────────────────────────────────────────────

def search_grocery_deals(query: str, limit: int = 10) -> list[dict]:
    """Search current offers by keyword."""
    params = {
        "r_lat": DEFAULT_LAT,
        "r_lng": DEFAULT_LNG,
        "r_radius": DEFAULT_RADIUS,
        "r_locale": "da_DK",
        "api_av": "0.3.0",
        "query": query,
        "offset": 0,
        "limit": limit,
    }
    resp = requests.get(f"{TJEK_BASE}/offers/search", params=params, timeout=10)
    resp.raise_for_status()
    raw = resp.json()
    return [_format_offer(o) for o in raw]


def list_stores() -> list[dict]:
    """Return all grocery chains in the database."""
    resp = requests.get(
        f"{TJEK_BASE}/dealers",
        params={"r_locale": "da_DK", "limit": 100},
        timeout=10,
    )
    resp.raise_for_status()
    return [{"id": d["id"], "name": d["name"]} for d in resp.json()]


def _format_offer(o: dict) -> dict:
    price = o.get("pricing", {}).get("price")
    currency = o.get("pricing", {}).get("currency", "DKK")
    qty = o.get("quantity", {})
    size = qty.get("size", {}).get("from")
    unit = qty.get("unit", {}).get("symbol", "")

    unit_price = None
    if price and size and size > 0:
        unit_price = f"{price / size:.2f} {currency}/{unit}"

    return {
        "name": o.get("heading", ""),
        "description": o.get("description", ""),
        "price": f"{price} {currency}" if price else None,
        "unit_price": unit_price,
        "store": o.get("branding", {}).get("name", ""),
        "valid_until": (o.get("run_till") or "")[:10],
        "size": f"{size} {unit}" if size else None,
    }


# ── Tool definitions (Claude schema) ───────────────────────────────────────

TOOLS = [
    {
        "name": "search_grocery_deals",
        "description": (
            "Search for current grocery discount offers in Danish supermarkets. "
            "Returns deals with prices, stores, and validity dates. "
            "Use this to find the cheapest option for any grocery item."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The grocery item in Danish, e.g. 'hakket oksekød', 'mælk', 'kylling'",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max number of results (default 8, max 24)",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_stores",
        "description": "List all Danish grocery chains covered by the deals database.",
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
]


# ── Tool executor ───────────────────────────────────────────────────────────

def execute_tool(name: str, inputs: dict) -> str:
    """Run a tool and return JSON string result."""
    if name == "search_grocery_deals":
        results = search_grocery_deals(
            query=inputs["query"],
            limit=inputs.get("limit", 8),
        )
        return json.dumps(results, ensure_ascii=False)

    if name == "list_stores":
        return json.dumps(list_stores(), ensure_ascii=False)

    return json.dumps({"error": f"Unknown tool: {name}"})


# ── Agent loop ──────────────────────────────────────────────────────────────

class GroceryAgent:
    def __init__(self):
        self.client = Anthropic(api_key=ANTHROPIC_API_KEY)
        self.history: list[dict] = []

    def chat(self, user_message: str) -> str:
        """Send a message and return the agent's final text response."""
        self.history.append({"role": "user", "content": user_message})

        for _ in range(5):  # max 5 tool-call rounds
            response = self.client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=1024,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=self.history,
            )

            # Add assistant turn to history
            self.history.append({"role": "assistant", "content": response.content})

            # Done — return text
            if response.stop_reason != "tool_use":
                text_blocks = [b.text for b in response.content if b.type == "text"]
                return "\n".join(text_blocks)

            # Execute tool calls and collect results
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue

                print(f"  [tool] {block.name}({json.dumps(block.input, ensure_ascii=False)})")
                result = execute_tool(block.name, block.input)

                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                })

            self.history.append({"role": "user", "content": tool_results})

        return "Fejl: for mange tool-kald."

    def reset(self):
        """Clear conversation history."""
        self.history = []


# ── CLI ─────────────────────────────────────────────────────────────────────

def main():
    print("🥬 Dagligvare Tilbuds-Agent")
    print("   Data fra etilbudsavis.dk")
    print("   Skriv 'quit' for at afslutte, 'reset' for ny samtale\n")

    agent = GroceryAgent()

    while True:
        try:
            user_input = input("Du: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nFarvel!")
            break

        if not user_input:
            continue
        if user_input.lower() == "quit":
            print("Farvel!")
            break
        if user_input.lower() == "reset":
            agent.reset()
            print("Samtale nulstillet.\n")
            continue

        print("Agent: ", end="", flush=True)
        reply = agent.chat(user_input)
        print(reply)
        print()


if __name__ == "__main__":
    main()

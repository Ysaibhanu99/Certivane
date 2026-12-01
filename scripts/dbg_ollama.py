import json, httpx, sys, time, asyncio
sys.path.insert(0, ".")
from config.settings import get_settings
s = get_settings()

SYS = 'You must ALWAYS format your response in valid JSON with top-level keys "plan" ({"steps":[{"step_number":1,"action":"...","justification":"...","expected_output":"..."}]}) and "output".'
PROMPT = 'OPERATOR TASK:\nWho designed Python?\n\nRETRIEVED CONTEXT:\n<retrieved_context>Python is a widely used high-level programming language.</retrieved_context>\n\nProduce the structured plan and the final grounded response in the requested JSON format.'

async def call(opts):
    t0 = time.time()
    async with httpx.AsyncClient(timeout=180.0) as c:
        r = await c.post(f"{s.OLLAMA_HOST}/api/generate", json={
            "model": s.OLLAMA_MODEL, "prompt": PROMPT, "system": SYS,
            "stream": False, "format": "json", "options": opts})
    print("opts=%s status=%d %.1fs" % (opts, r.status_code, time.time() - t0))
    d = r.json()
    print("  raw:", (d.get("response") or "")[:400].replace("\n", " | "))

asyncio.get_event_loop().run_until_complete(call({"temperature": 0.0, "seed": 42}))
asyncio.get_event_loop().run_until_complete(call({}))

import asyncio, os, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from app.services.agent import call_ollama_llm

SYS = 'You must ALWAYS format your response in valid JSON with top-level keys "plan" ({"steps":[{"step_number":1,"action":"...","justification":"...","expected_output":"..."}]}) and "output".'
PROMPT = 'OPERATOR TASK:\nWho designed Python?\n\nRETRIEVED CONTEXT:\n<retrieved_context>Python is a widely used high-level programming language.</retrieved_context>\n\nProduce the structured plan and the final grounded response in the requested JSON format.'

async def main():
    t0 = time.time()
    try:
        plan, out = await asyncio.wait_for(call_ollama_llm(PROMPT, SYS, timeout_seconds=120), timeout=200)
        print("ok in %.1fs, out=%r" % (time.time() - t0, out[:120]))
    except Exception as e:
        print("FAIL after %.1fs: %s: %s" % (time.time() - t0, type(e).__name__, str(e)[:200]))

asyncio.get_event_loop().run_until_complete(main())

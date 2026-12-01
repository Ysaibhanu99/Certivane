import asyncio, asyncpg, os

async def main():
    c = await asyncpg.connect(host="localhost", port=5432, user="vaultmind",
                              password=os.getenv("POSTGRES_PASSWORD", ""), database="certivane")
    try:
        cols = await c.fetch("SELECT column_name, data_type, column_default FROM information_schema.columns WHERE table_name = 'login_attempts' ORDER BY ordinal_position")
        for r in cols:
            print("COL", r["column_name"], r["data_type"], (r["column_default"] or "")[:60])
        rows = await c.fetch("SELECT id, ip_address, success, attempted_at FROM login_attempts ORDER BY id DESC LIMIT 12")
        for r in rows:
            print("ROW", r["id"], r["ip_address"], r["success"], r["attempted_at"])
    finally:
        await c.close()

asyncio.get_event_loop().run_until_complete(main())

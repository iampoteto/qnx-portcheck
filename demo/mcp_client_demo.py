"""Drive qnx-port-mcp over stdio exactly as a coding agent would, printing each tool call."""
import asyncio, json, os, sys, textwrap
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT = sys.argv[1]          # patched LMDB 0.9
DEV = sys.argv[2] if len(sys.argv) > 2 else None   # stock LMDB mdb.master3 (links -ldl)

def show(name, args, text, keys=None, n=900):
    print(f"\n\033[1;36m> tool call: {name}({', '.join(f'{k}={v!r}' for k, v in args.items())})\033[0m")
    try:
        d = json.loads(text)
        if keys:
            d = {k: d[k] for k in keys if k in d}
        out = json.dumps(d, indent=1)
    except Exception:
        out = text
    print(textwrap.shorten(out, n, placeholder=" ...") if "\n" not in out else out[:n] + (" ..." if len(out) > n else ""))

async def main():
    params = StdioServerParameters(command=sys.executable, args=["-m", "qnx_portcheck.mcp_server"], env=dict(os.environ))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("\033[1mMCP server qnx-port exposes:\033[0m", ", ".join(t.name for t in tools.tools))
            async def call(name, keys=None, n=900, **args):
                res = await s.call_tool(name, args)
                text = res.content[0].text
                show(name, args, text, keys, n)
                await asyncio.sleep(float(os.environ.get("DEMO_PAUSE", "0")))
                return json.loads(text) if text.startswith(("{", "[")) else text
            await call("qnx_sdp_status", n=300)
            await call("qnx_lookup", api="pthread_mutexattr_setpshared", n=500)
            if DEV:
                await call("qnx_build", keys=["ok", "diagnostics"], n=600, path=DEV, make_args=["mdb_stat"])
            b = await call("qnx_build", keys=["ok", "diagnostics"], n=300, path=PROJECT,
                           make_args=["LDL=", "all", "mtest", "mtest3"])
            await call("qnx_run", keys=["ok", "exit_code", "stdout", "stderr", "target_uname"], n=700,
                       binary=f"{PROJECT}/mdb_stat", args="-V")
            await call("qnx_target_exec", keys=["ok", "stdout"], n=400,
                       command="cd /data/lmdb-test && rm -rf testdb && mkdir testdb && ./mtest3 >/dev/null && echo mtest3 PASS")

asyncio.run(main())

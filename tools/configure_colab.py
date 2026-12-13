"""Configure Google's local Colab bridge in this trusted Codex project only."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".codex" / "config.toml"


async def verify(program):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = StdioServerParameters(command=str(program), env={"PYTHONUTF8": "1"})
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            names = [t.name for t in (await session.list_tools()).tools]
            if "open_colab_browser_connection" not in names:
                raise RuntimeError(f"Colab bootstrap unavailable: {names}")
            print("Colab MCP initialized. Available before login:", ", ".join(names))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify only, no config edits.")
    args = parser.parse_args()
    program = Path(sys.executable).parent / ("colab-mcp.exe" if os.name == "nt" else "colab-mcp")
    if not program.is_file() or not program.is_relative_to(ROOT / ".local" / "colab-env"):
        raise SystemExit("Use the isolated .local/colab-env Python with colab-mcp installed.")
    existing = CONFIG.read_text(encoding="utf-8") if CONFIG.exists() else ""
    entry = tomllib.loads(existing).get("mcp_servers", {}).get("colab")
    if entry is not None and entry.get("command") != str(program):
        raise SystemExit("An existing colab entry uses another program. Left it untouched.")
    if args.check and not entry:
        raise SystemExit("Missing project colab entry.")
    asyncio.run(asyncio.wait_for(verify(program), timeout=90))
    if entry is None:
        CONFIG.parent.mkdir(exist_ok=True)
        addition = (
            "\n[mcp_servers.colab]\ncommand = " + json.dumps(str(program)) +
            '\nstartup_timeout_sec = 90\ntool_timeout_sec = 180\n'
            'env = { PYTHONUTF8 = "1" }\n'
        )
        tomllib.loads(existing + addition)
        with CONFIG.open("a", encoding="utf-8") as out:
            out.write(addition)
    print("Project configuration:", CONFIG)


if __name__ == "__main__":
    main()

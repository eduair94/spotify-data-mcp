#!/usr/bin/env python3
"""Spotify play counts, monthly listeners and charts from the command line. Python 3.8+, standard library only.

  spotify-data.py tools                      list the tools and their arguments (free)
  spotify-data.py call TOOL name=value ...   run one tool, print its JSON answer

Exit codes: 0 answered, 2 the service refused the call, 1 usage or network error.
The key is read from the SPOTIFY_API_KEY environment variable and is only ever sent to spotify-proxy.checkleaked.cc.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

URL = "https://spotify-proxy.checkleaked.cc/mcp"
KEY_ENV = "SPOTIFY_API_KEY"
KEY_HELP = "Free trial key, 500 requests, no card: https://spotify.checkleaked.cc/pricing#trial"
AGENT = "spotify-data-skill/1.0.0"
KEY_REQUIRED = True


class Refused(Exception):
    """The service answered, and the answer is a refusal."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the key to another host."""

    def redirect_request(self, *args, **kwargs):
        return None


def rpc(method, params, key=None, timeout=90):
    headers = {
        "content-type": "application/json",
        "accept": "application/json, text/event-stream",
        "user-agent": AGENT,
    }
    if key:
        headers["authorization"] = "Bearer " + key
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    request = urllib.request.Request(URL, json.dumps(payload).encode("utf-8"), headers)
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=timeout) as answer:
            text = answer.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        raise Refused("HTTP %s: %s" % (error.code, error.read().decode("utf-8", "replace")[:400]))
    except (urllib.error.URLError, OSError) as error:
        raise ConnectionError("Could not reach spotify-proxy.checkleaked.cc: %s" % getattr(error, "reason", error))
    if not text.lstrip().startswith("{"):
        text = "".join(line[5:].strip() for line in text.splitlines() if line.startswith("data:"))
    message = json.loads(text)
    if "error" in message:
        raise Refused(message["error"].get("message", "The service refused the call."))
    return message["result"]


def list_tools():
    return rpc("tools/list", {})["tools"]


def convert(name, text, schema):
    """Command line text to the type the tool asks for."""
    kind = schema.get("type")
    if kind in ("integer", "number"):
        try:
            return int(text) if kind == "integer" else float(text)
        except ValueError:
            raise ValueError("%s must be a number, not '%s'" % (name, text))
    if kind == "boolean":
        if text.lower() not in ("true", "false"):
            raise ValueError("%s must be true or false" % name)
        return text.lower() == "true"
    if kind == "array":
        return [part.strip() for part in text.split(",") if part.strip()]
    return text


def read_arguments(pairs, tool):
    known = tool["inputSchema"].get("properties", {})
    values = {}
    for pair in pairs:
        name, sign, text = pair.partition("=")
        if not sign:
            raise ValueError("Write arguments as name=value, not '%s'" % pair)
        if name not in known:
            raise ValueError("%s has no argument '%s'. It takes: %s" % (tool["name"], name, ", ".join(known) or "none"))
        values[name] = convert(name, text, known[name])
    missing = [name for name in tool["inputSchema"].get("required", []) if name not in values]
    if missing:
        raise ValueError("%s needs: %s" % (tool["name"], ", ".join(missing)))
    return values


def cut(value, rows):
    """Shorten every list to `rows` items and say how many there were."""
    if isinstance(value, dict):
        return {name: cut(item, rows) for name, item in value.items()}
    if isinstance(value, list):
        short = [cut(item, rows) for item in value[:rows]]
        return short + [{"_truncated": "%d of %d shown" % (rows, len(value))}] if len(value) > rows else short
    return value


def describe(tool):
    schema = tool["inputSchema"]
    required = schema.get("required", [])
    return {
        "name": tool["name"],
        "description": tool.get("description", ""),
        "arguments": {
            name: {
                "type": item.get("type"),
                "required": name in required,
                "description": item.get("description", ""),
                **({"values": item["enum"]} if "enum" in item else {}),
            }
            for name, item in schema.get("properties", {}).items()
        },
    }


def run(options):
    if options.command == "tools":
        return [describe(tool) for tool in list_tools()]
    tools = {tool["name"]: tool for tool in list_tools()}
    if options.tool not in tools:
        raise ValueError("There is no tool '%s'. Tools: %s" % (options.tool, ", ".join(tools)))
    values = read_arguments(options.arguments, tools[options.tool])
    key = os.environ.get(KEY_ENV, "").strip()
    if KEY_REQUIRED and not key:
        raise ValueError("Set %s first. %s" % (KEY_ENV, KEY_HELP))
    result = rpc("tools/call", {"name": options.tool, "arguments": values}, key)
    text = "\n".join(part.get("text", "") for part in result.get("content", []))
    try:
        body = json.loads(text)
    except ValueError:
        body = text
    if result.get("isError"):
        raise Refused(body if isinstance(body, str) else json.dumps(body, ensure_ascii=False))
    return body


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command")
    commands.required = True
    commands.add_parser("tools", help="list the tools and their arguments (free)")
    call = commands.add_parser("call", help="run one tool")
    call.add_argument("tool")
    call.add_argument("arguments", nargs="*", metavar="name=value", help="lists are comma separated")
    call.add_argument("--max-rows", type=int, default=50, help="shorten lists to this many items, 0 for all (default 50)")
    call.add_argument("--out", help="write the whole answer to this file instead of printing it")
    options = parser.parse_args()
    try:
        body = run(options)
    except Refused as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 2
    except (ValueError, ConnectionError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1
    if options.command == "call" and options.out:
        with open(options.out, "w", encoding="utf-8") as file:
            json.dump(body, file, ensure_ascii=False, indent=2)
        body = {"saved": options.out}
    elif options.command == "call" and options.max_rows > 0:
        body = cut(body, options.max_rows)
    print(json.dumps(body, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

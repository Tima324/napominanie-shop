import json, os, urllib.request, urllib.error
tok = os.environ["GH_MODELS_TOKEN"]
body = {"model": "openai/gpt-4.1-mini", "messages": [{"role": "user", "content": "Скажи привет одним словом"}]}
for url in ["https://models.github.ai/inference/chat/completions",
            "https://models.github.ai/orgs/Tima324/inference/chat/completions",
            "https://models.inference.ai.azure.com/chat/completions"]:
    for acc in ["application/json", "application/vnd.github+json"]:
        b = dict(body)
        if "azure" in url: b["model"] = "gpt-4.1-mini"
        req = urllib.request.Request(url, data=json.dumps(b).encode(), method="POST", headers={
            "Authorization": "Bearer " + tok, "Content-Type": "application/json", "Accept": acc,
            "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                out = f"{r.status} {r.headers.get('content-type')} {r.read()[:200]!r}"
        except urllib.error.HTTPError as e:
            out = f"HTTP {e.code} {e.read()[:200]!r}"
        except Exception as e:
            out = repr(e)
        print(f"::notice::{url} | {acc} | {out}")

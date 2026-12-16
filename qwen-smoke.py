import json,time,urllib.request,sys,os
base="http://127.0.0.1:8000/v1/"
model="Qwen/Qwen3.8-27B-FP8"
end=time.monotonic()+900
while time.monotonic()<end:
    os.kill(int(sys.argv[1]),0)
    try:
        with urllib.request.urlopen(base+"models",timeout=4) as r:
            models=json.load(r)["data"]
        break
    except OSError: time.sleep(5)
else: raise TimeoutError("vLLM did not start")
assert model in [x["id"] for x in models]
data={"model":model,"messages":[{"role":"user","content":"Reply only with the result of 13+29 in decimal digits."}],"max_tokens":64,"temperature":0,"chat_template_kwargs":{"enable_thinking":False}}
req=urllib.request.Request(base+"chat/completions",json.dumps(data).encode(),{"Content-Type":"application/json"})
with urllib.request.urlopen(req,timeout=150) as r:
    out=json.load(r)
answer=out["choices"][0]["message"]["content"]
print("MODEL",out["model"],"ANSWER",answer, "USAGE",out["usage"])
assert "42" in answer
print("CHAT_OK")


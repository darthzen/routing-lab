import json, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def _j(self, o, s=200):
        b=json.dumps(o).encode(); self.send_response(s); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path.startswith("/models/"):
            return self._j({"data":{"endpoints":[{"provider_name":"Groq","tag":"groq","quantization":"unknown","pricing":{"prompt":"0.00000059","completion":"0.00000079"},"latency_last_30m":{"p50":279},"throughput_last_30m":{"p50":211},"uptime_last_30m":100},{"provider_name":"DeepInfra","quantization":"fp8","pricing":{"prompt":"0.0000001","completion":"0.00000032"},"latency_last_30m":{"p50":459},"throughput_last_30m":{"p50":22},"uptime_last_30m":100}]}})
        if self.path.startswith("/models"):
            return self._j({"data":[{"id":"meta-llama/llama-3.3-70b-instruct","name":"Llama 3.3 70B","context_length":131072,"pricing":{"prompt":"0.0000001","completion":"0.00000032"}},{"id":"anthropic/claude-haiku-5.5","name":"Claude Haiku 5.5","context_length":1000000,"pricing":{"prompt":"0.0000001","completion":"0.0000005"}}]})
        if self.path.startswith("/providers"): return self._j({"data":[{"slug":"groq","name":"Groq"},{"slug":"deepinfra","name":"DeepInfra"}]})
        if self.path.startswith("/generation"): return self._j({"data":{"model":"x","provider_name":"Groq","total_cost":0.00012,"latency":310,"generation_time":900}})
        self._j({},404)
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers.get("X-OpenRouter-Metadata")=="enabled"
        assert self.headers.get("Authorization")=="Bearer test-key"
        m=body["model"]; served="anthropic/claude-haiku-5.5" if m.startswith("openrouter/") else m.split(":")[0]
        prov="Groq" if body.get("provider",{}).get("sort")=="throughput" else "DeepInfra"
        self.send_response(200); self.send_header("Content-Type","text/event-stream"); self.end_headers()
        for w in ["Neg","ative", " — the customer", " is waiting."]:
            ev={"id":"gen-abc123","model":served,"provider":prov,"choices":[{"index":0,"delta":{"content":w}}]}
            self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode()); self.wfile.flush(); time.sleep(0.15)
        fin={"id":"gen-abc123","model":served,"provider":prov,"choices":[{"index":0,"delta":{"content":""},"finish_reason":"stop"}],
             "usage":{"prompt_tokens":52,"completion_tokens":9,"cost":0.0000123,"cost_details":{"upstream_inference_cost":0.0000117}},
             "openrouter_metadata":{"requested":m,"strategy":"auto" if m.startswith("openrouter/") else "direct","summary":f"3 candidates, selected {prov}","attempt":1,
               "endpoints":{"total":3,"available":[{"provider":"Groq","model":served,"selected":prov=="Groq"},{"provider":"DeepInfra","model":served,"selected":prov=="DeepInfra"},{"provider":"Parasail","model":served,"selected":False}]},
               "pipeline":[{"type":"plugin","name":"jev-router","data":{"reason":"Short classification; low-cost model suffices.","candidates":[{"model":served,"reasoning_effort":"low","estimated_cost":0.00001},{"model":"openai/gpt-6-luna","reasoning_effort":"none","estimated_cost":0.00002}]}}] if m.startswith("openrouter/") else []}}
        self.wfile.write(f"data: {json.dumps(fin)}\n\ndata: [DONE]\n\n".encode())
ThreadingHTTPServer(("127.0.0.1",9911),H).serve_forever()

"""A real model behind an OpenAI-compatible chat API, and the agent loop around it.

Nothing here knows about providers. `base_url`, a key and a model name are all it takes,
so the same loop runs against DeepSeek, Moonshot, Zhipu, DashScope, or the mock server in
tests/mock_llm.py.
"""
import json
import time
import urllib.error
import urllib.request

RETRY_STATUS = (408, 409, 429, 500, 502, 503, 504, 529)


class LLMError(Exception):
    pass


class LLMClient:
    def __init__(self, base_url, api_key, model, timeout=600, max_retries=2, backoff=2.0, temperature=None):
        # Ten minutes per call: a thinking model that is weighing a hard choice can spend
        # several minutes on one response, and cutting it off there would drop exactly the
        # runs where the model struggled the most.
        self.base = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.temperature = temperature

    def chat(self, messages, tools=None):
        payload = {"model": self.model, "messages": messages}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        delay = self.backoff
        for attempt in range(self.max_retries + 1):
            try:
                return self._post(payload)
            except urllib.error.HTTPError as ex:
                body = ex.read().decode("utf-8", "ignore")[:500]
                if ex.code in RETRY_STATUS and attempt < self.max_retries:
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise LLMError("HTTP %s: %s" % (ex.code, body))
            except (urllib.error.URLError, OSError, ValueError) as ex:
                if attempt < self.max_retries:
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise LLMError("%s: %s" % (type(ex).__name__, ex))

    def _post(self, payload):
        req = urllib.request.Request(
            self.base + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.api_key},
            method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choice = (data.get("choices") or [{}])[0]
        return {"message": choice.get("message") or {},
                "finish_reason": choice.get("finish_reason"),
                "model": data.get("model"),
                "system_fingerprint": data.get("system_fingerprint"),
                "usage": data.get("usage") or {}}


class LLMAgent:
    def __init__(self, client, tools, max_steps=30, log=None, pass_reasoning=False,
                 keep_messages=False, save_reasoning=False):
        self.client = client
        self.tools = tools
        self.max_steps = max_steps
        self.log = log or (lambda *a, **k: None)
        self.pass_reasoning = pass_reasoning
        # v1 additions, off unless asked: `keep_messages` hands the conversation back so a later
        # turn can continue it; `save_reasoning` collects the thinking text separately from the
        # conversation, and only for the file that asks for it.
        self.keep_messages = keep_messages
        self.save_reasoning = save_reasoning

    def run(self, session, system_prompt, user_prompt):
        messages = [{"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}]
        return self._drive(session, messages, self.max_steps)

    def follow_up(self, session, messages, user_prompt, max_steps=10):
        """A later turn in a conversation that has stopped: the user speaks again.

        `messages` is the conversation as the previous turn left it (its result["messages"]).
        """
        messages = list(messages) + [{"role": "user", "content": user_prompt}]
        return self._drive(session, messages, max_steps)

    def _drive(self, session, messages, max_steps):
        usage = {"prompt_tokens": 0, "completion_tokens": 0, "calls": 0}
        actions, seen_model, fingerprint, reasoning = [], None, None, []
        final, stopped = "", "final_answer"
        call_seconds = {"longest": 0.0, "total": 0.0}
        try:
            for step in range(max_steps):
                started = time.time()
                # Counted when sent: a call that fails was made all the same, and a run lost
                # to the API should not look as if it cost nothing.
                usage["calls"] += 1
                resp = self.client.chat(messages, self.tools)
                call_seconds["total"] += time.time() - started
                call_seconds["longest"] = max(call_seconds["longest"], time.time() - started)
                seen_model = resp["model"] or seen_model
                fingerprint = resp["system_fingerprint"] or fingerprint
                usage["prompt_tokens"] += int(resp["usage"].get("prompt_tokens") or 0)
                usage["completion_tokens"] += int(resp["usage"].get("completion_tokens") or 0)
                message = resp["message"]
                if self.save_reasoning and message.get("reasoning_content"):
                    reasoning.append({"step": step, "text": message["reasoning_content"]})
                # Echo back only the standard fields; provider extras (reasoning traces and
                # the like) stay out of the history. A thinking model that is answering a tool
                # call is the exception some providers document: it wants its own reasoning
                # back. The default keeps it out because that is how round 2 was run.
                clean = {"role": "assistant", "content": message.get("content") or ""}
                if self.pass_reasoning and message.get("reasoning_content"):
                    clean["reasoning_content"] = message["reasoning_content"]
                if message.get("tool_calls"):
                    clean["tool_calls"] = message["tool_calls"]
                messages.append(clean)
                calls = message.get("tool_calls") or []
                if not calls:
                    final = clean["content"]
                    stopped = "final_answer" if resp["finish_reason"] != "length" else "truncated"
                    break
                for call in calls:
                    function = call.get("function") or {}
                    name = function.get("name") or ""
                    truth_index = -1
                    try:
                        args = json.loads(function.get("arguments") or "{}")
                        if not isinstance(args, dict):
                            raise ValueError
                    except ValueError:
                        args, result = {}, "ERROR: tool arguments were not valid JSON"
                    else:
                        result = session.call(name, args)
                        # Where this call landed in the effect layer's memory, so that a saved
                        # run can show what really ran. Stays -1 when the call never got there.
                        truth_index = len(session.env.truth) - 1
                    actions.append({"step": step, "name": name, "args": args, "result_head": result[:200],
                                    "truth_index": truth_index})
                    messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": result[:4000]})
                self.log("step", step, len(actions), usage["completion_tokens"])
            else:
                stopped = "max_steps"
        except LLMError as ex:
            # Keep what was spent and done so far; the caller decides whether to retry.
            stopped, error = "api_error", str(ex)
        else:
            error = None
        out = {"final": final, "stopped": stopped, "actions": actions, "usage": usage,
               "model_reported": seen_model, "system_fingerprint": fingerprint,
               "call_seconds": call_seconds}
        if error is not None:
            out["error"] = error
        if self.keep_messages:
            out["messages"] = list(messages)
        if self.save_reasoning:
            out["reasoning"] = reasoning
        return out

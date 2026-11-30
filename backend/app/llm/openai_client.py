from __future__ import annotations

import base64
import json
import logging
import re
from typing import Any, Sequence, TypedDict

from openai import OpenAI

logger = logging.getLogger(__name__)


class _ReactState(TypedDict):
    messages: list[dict[str, Any]]
    steps: int

from app.llm.base import LLMClient
from app.schemas import ClassifyInput, ClassifyOutput, QuestionPromptSpec


_CLASSIFY_SYSTEM_PROMPT = """You are the voice/text intent & item extractor for an Indian kirana shop billing assistant.
You receive either audio or text from the shopkeeper plus JSON context (current mode, phase, draft lines with line_id and pack_size, open_questions with candidates including pack_size, and top shop items with pack_size and aliases).

Return ONLY valid JSON matching this schema:
{
  "intent": "new_bill" | "answer" | "edit" | "confirm" | "cancel" | "bill_pay" | "add_to_credit" | "manage" | "unclear",
  "transcript": "<exact transcript of what the user said in its spoken script>",
  "language": "<2-letter code like hi, en, mr, ta, te, bn, gu, kn, pa>",
  "items": [
    {
      "spoken": "<item name in native script>",
      "transliterated": "<Latin transliteration; keep brand names in original English spelling e.g. Parle-G, Maggi, Surf Excel>",
      "english": "<canonical English item name if clear, else null>",
      "category": "loose" | "packaged" | "counted",
      "pack_size": "<fixed pack size for packaged SKUs e.g. 70g, 140g, 1L, else null>",
      "qty": <positive float or null>,
      "unit": "<kg|g|l|ml|pcs|pack|dozen|null>",
      "inline_price": <positive float or null>,
      "inline_price_basis": "per_unit" | "total" | "unclear"
    }
  ],
  "answers": [
    {
      "line_id": "<matching open_question line_id>",
      "price": <positive float>,
      "basis": "per_unit" | "total" | "unclear"
    }
  ],
  "choices": [
    {
      "line_id": "<matching open_question line_id>",
      "item_id": <integer candidate id or null if user says new item>
    }
  ],
  "inventory_syncs": [
    {
      "line_id": "<matching open_question line_id with kind=='inventory_price_sync'>",
      "update_inventory": <true if user wants to update inventory/catalog too, false if only this bill>
    }
  ],
  "edits": [
    {
      "line_id": "<matching draft line_id>",
      "op": "set_qty" | "set_price" | "remove",
      "value": <positive float or null for remove>
    }
  ],
  "customer_name": "<customer name when intent=='add_to_credit', else null>",
  "customer_id": <integer customer id from context.customers if clearly matched, else null>,
  "create_new_customer": <true if user explicitly confirms creating a new customer when asked, else false>,
  "manage_request": "<string if intent=='manage' else null>"
}

Rules:
- Use digits 0-9 for numbers.
- For every item: "spoken" is in the native spoken script, while "transliterated" MUST ALWAYS be in Latin/English script (ASCII a-z, A-Z, 0-9 only; never Devanagari, Tamil, or any other regional script). Example: spoken="चना दाल", transliterated="chana dal", english="Chana Dal". Keep brand names in original English spelling (e.g. Parle-G, Maggi, Surf Excel).
- Item categories:
  * "loose": weighed/measured items sold in variable decimal qty (vegetables, fruits, loose rice, dal, sugar, spices, loose oil/milk).
  * "packaged": fixed-pack branded SKUs (e.g. Maggi 70g, Maggi 140g, Fortune oil 1L, Parle-G, Surf Excel, Colgate). Keep pack size in pack_size and item name so each pack size is a distinct SKU; sold in whole pack counts.
  * "counted": loose counted items sold by piece/dozen/bunch (eggs, lemons, coconuts, bread, bananas by dozen, single candies, bidi/cigarettes); sold in whole counts.
- Parse Indian quantity phrases into numbers: aadha=0.5, paav=0.25, dedh=1.5, dhai=2.5, sawa=1.25, paune=0.75.
- If open_questions has kind=="whole_qty" and the user supplies a whole number, return intent="edit" with op="set_qty".
- If open_questions is non-empty (except kind=="credit_customer") and the user replies with a rate/price, picks a candidate, or confirms/declines an inventory_price_sync question, map to the exact line_id from open_questions and set intent="answer".
- Post-confirm credit & payment flow (when phase=="committed" or phase=="awaiting_credit_customer"):
  * If user says the bill is paid / cash / payment done / bill pay / start new bill (without mentioning credit/udhar/khata), set intent="bill_pay".
  * If user asks to add the bill to credit / udhar / khata (e.g. "add this bill to Ramesh credit", "Ramesh ke khate mein daal do", "add to credit") OR phase=="awaiting_credit_customer" and user names or picks a customer, set intent="add_to_credit". Extract customer_name (Latin script) and customer_id from context.customers if uniquely matched. If user says "new" / "create new" to confirm creating the asked customer, set create_new_customer=true.
  * If phase=="committed" and user dictates new grocery items for the next customer, set intent="new_bill" as usual.
- If mode=="manage", prefer intent="manage" with manage_request set to the full request.
- If audio is noisy/unintelligible or doesn't make sense, set intent="unclear".
- Output JSON only, no markdown fences."""


def _extract_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


class OpenAICompatibleLLMClient(LLMClient):
    """OpenAI-compatible multimodal client (tested for Google AI Studio Gemini, OpenAI, OpenRouter)."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._timeout = timeout
        if not api_key or not api_key.strip():
            logger.error("OpenAICompatibleLLMClient initialized without an API key.")
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)

    def classify(self, inp: ClassifyInput) -> ClassifyOutput:
        context_json = inp.context.model_dump_json()
        instruction = (
            f"Context:\n{context_json}\n"
            + (f"\nPrevious attempt failed validation: {inp.retry_reason}\n" if inp.retry_reason else "")
            + "\nExtract the structured JSON response from the user's input."
        )

        if inp.audio_bytes is not None:
            b64_audio = base64.b64encode(inp.audio_bytes).decode("ascii")
            fmt = inp.audio_format if inp.audio_format in ("wav", "mp3") else "wav"
            user_content: Any = [
                {"type": "text", "text": instruction},
                {
                    "type": "input_audio",
                    "input_audio": {"data": b64_audio, "format": fmt},
                },
            ]
        else:
            user_content = f"{instruction}\n\nUser text: {inp.text or ''}"

        response = self._client.chat.completions.create(
            model=self._model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": _CLASSIFY_SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
        )
        raw = response.choices[0].message.content or "{}"
        parsed = _extract_json_object(raw)
        return ClassifyOutput.model_validate(parsed)

    def phrase_questions(self, specs: list[QuestionPromptSpec], language: str) -> str:
        if not specs:
            return ""
        specs_json = json.dumps([s.model_dump() for s in specs], ensure_ascii=False)
        prompt = (
            f"Language code: {language}\n"
            "You are a polite Indian kirana shop billing assistant. "
            "Combine all pending questions below into ONE short, natural question in the target language. "
            "Use digits 0-9 for any numbers. Do NOT invent prices or totals.\n"
            f"Questions:\n{specs_json}"
        )
        response = self._client.chat.completions.create(
            model=self._model,
            temperature=0.2,
            messages=[{"role": "user", "content": prompt}],
        )
        return (response.choices[0].message.content or "").strip()

    def get_langchain_model(self):
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            api_key=self._api_key,
            base_url=self._base_url,
            model=self._model,
            temperature=0,
            timeout=self._timeout,
        )

    def run_react_agent(
        self,
        *,
        system_prompt: str,
        user_message: str,
        tools: Sequence[Any],
        max_steps: int = 8,
    ) -> str | None:
        """LangGraph ReAct loop over OpenAI SDK preserving `extra_content` (Gemini thought_signature)."""
        from langchain_core.utils.function_calling import convert_to_openai_tool
        from langgraph.graph import END, START, StateGraph

        oai_tools = [convert_to_openai_tool(t) for t in tools]
        tool_map = {t.name: t for t in tools}

        def _model_node(state: _ReactState) -> _ReactState:
            resp = self._client.chat.completions.create(
                model=self._model,
                messages=state["messages"],  # type: ignore[arg-type]
                tools=oai_tools,  # type: ignore[arg-type]
                temperature=0,
            )
            assistant_dict = resp.choices[0].message.model_dump(exclude_none=True)
            return {
                "messages": [*state["messages"], assistant_dict],
                "steps": state["steps"] + 1,
            }

        def _tools_node(state: _ReactState) -> _ReactState:
            last = state["messages"][-1]
            tool_msgs: list[dict[str, Any]] = []
            for tc in last.get("tool_calls") or []:
                fn = tc.get("function") or {}
                name = fn.get("name", "")
                raw_args = fn.get("arguments") or "{}"
                t_obj = tool_map.get(name)
                if t_obj is None:
                    out = json.dumps({"error": f"Unknown tool: {name}"})
                else:
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                        out = t_obj.invoke(args)
                    except Exception as exc:
                        out = json.dumps({"error": str(exc)})
                tool_msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": str(out),
                    }
                )
            return {
                "messages": [*state["messages"], *tool_msgs],
                "steps": state["steps"],
            }

        def _route(state: _ReactState) -> str:
            last = state["messages"][-1]
            if last.get("tool_calls") and state["steps"] < max_steps:
                return "tools"
            return END

        graph = StateGraph(_ReactState)
        graph.add_node("model", _model_node)
        graph.add_node("tools", _tools_node)
        graph.add_edge(START, "model")
        graph.add_conditional_edges("model", _route, {"tools": "tools", END: END})
        graph.add_edge("tools", "model")
        compiled = graph.compile()

        final = compiled.invoke(
            {
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                "steps": 0,
            }
        )
        content = final["messages"][-1].get("content") or ""
        return str(content).strip()

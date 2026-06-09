from __future__ import annotations

import json
import operator
from pathlib import Path
from typing import Any, Annotated

from app.config import Settings
from app.state import ShoppingState
from app.prompts import (
    SUPERVISOR_PROMPT,
    POLICY_WORKER_PROMPT,
    DATA_WORKER_PROMPT,
    RESPONSE_WORKER_PROMPT,
)
from langgraph.graph import StateGraph, END

_assistant: ShoppingAssistant | None = None


class ShoppingAssistant:
    """Student scaffold.

    Mục tiêu:
    - Dùng `Settings` để load config.
    - Dùng provider trong `src/provider/`.
    - Dùng embedding loader thật trong `src/rag/embeddings.py`.
    - Tự hoàn thiện phần còn lại: graph, routing, tool calling, RAG search, response synthesis.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.load()

        from provider import get_chat_model
        from app.data_access import ShoppingDataStore, build_data_tools
        from rag.vector_store import ChromaPolicyStore
        from rag.embeddings import SentenceTransformerEmbeddings

        self.model = get_chat_model(self.settings)
        self.store = ShoppingDataStore(self.settings.orders_path)
        self.embeddings = SentenceTransformerEmbeddings(self.settings.embedding_model_name)
        self.vector_store = ChromaPolicyStore(
            persist_directory=self.settings.chroma_dir,
            embedding_model=self.embeddings,
        )
        self.tools = build_data_tools(self.store)

        global _assistant
        _assistant = self

        self.graph = build_graph()

    def ask(
        self,
        question: str,
        trace_file: Path | None = None,
        rebuild_index: bool = False,
    ) -> dict[str, Any]:
        if rebuild_index:
            self.vector_store.rebuild(self.settings.policy_path)
        else:
            self.vector_store.ensure_index(self.settings.policy_path)

        initial_state = {
            "question": question,
            "route": {},
            "policy_result": {},
            "data_result": {},
            "final_answer": "",
            "trace": [],
        }

        result_state = self.graph.invoke(initial_state)

        if trace_file:
            trace_file = Path(trace_file)
            trace_file.parent.mkdir(parents=True, exist_ok=True)
            with open(trace_file, "w", encoding="utf-8") as f:
                json.dump(result_state, f, ensure_ascii=False, indent=2)

        return {
            "route": result_state.get("route", {}),
            "policy_result": result_state.get("policy_result", {}),
            "data_result": result_state.get("data_result", {}),
            "final_answer": result_state.get("final_answer", ""),
            "trace": result_state.get("trace", []),
        }

    def run_batch(
        self,
        test_file: Path,
        output_dir: Path,
        rebuild_index: bool = False,
    ) -> dict[str, Any]:
        if rebuild_index:
            self.vector_store.rebuild(self.settings.policy_path)
        else:
            self.vector_store.ensure_index(self.settings.policy_path)

        with open(test_file, "r", encoding="utf-8") as f:
            test_cases = json.load(f)

        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        results = []
        correct_routes = 0
        correct_statuses = 0

        for case in test_cases:
            case_id = case["id"]
            question = case["question"]
            expected_route = case.get("expected_route", [])
            expected_status = case.get("expected_status", "ok")

            trace_path = output_dir / f"{case_id}_trace.json"
            res = self.ask(question, trace_file=trace_path)

            actual_route = []
            route_dec = res.get("route", {})
            if route_dec.get("status") != "clarification_needed":
                if route_dec.get("needs_policy"):
                    actual_route.append("policy")
                if route_dec.get("needs_data"):
                    actual_route.append("data")

            route_match = set(actual_route) == set(expected_route)
            if route_match:
                correct_routes += 1

            actual_status = "ok"
            final_ans = res.get("final_answer", "")
            if "Status: clarification_needed" in final_ans or route_dec.get("status") == "clarification_needed":
                actual_status = "clarification_needed"
            elif "Status: not_found" in final_ans:
                actual_status = "not_found"

            status_match = actual_status == expected_status
            if status_match:
                correct_statuses += 1

            results.append({
                "id": case_id,
                "question": question,
                "expected_route": expected_route,
                "actual_route": actual_route,
                "route_match": route_match,
                "expected_status": expected_status,
                "actual_status": actual_status,
                "status_match": status_match,
                "final_answer": final_ans,
            })

        summary = {
            "total_cases": len(test_cases),
            "correct_routes": correct_routes,
            "route_accuracy": correct_routes / len(test_cases) if test_cases else 0.0,
            "correct_statuses": correct_statuses,
            "status_accuracy": correct_statuses / len(test_cases) if test_cases else 0.0,
            "results": results,
        }

        summary_path = output_dir / "summary.json"
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        return summary


def parse_json_response(content: str) -> dict[str, Any]:
    content = content.strip()
    if content.startswith("```json"):
        content = content[7:]
    elif content.startswith("```"):
        content = content[3:]
    if content.endswith("```"):
        content = content[:-3]
    content = content.strip()
    try:
        return json.loads(content)
    except Exception:
        start = content.find("{")
        end = content.rfind("}")
        if start != -1 and end != -1:
            try:
                return json.loads(content[start:end+1])
            except Exception:
                pass
        return {}


def build_graph() -> Any:
    workflow = StateGraph(ShoppingState)

    workflow.add_node("supervisor", supervisor_node)
    workflow.add_node("worker_1_policy", worker_1_policy_node)
    workflow.add_node("worker_2_data", worker_2_data_node)
    workflow.add_node("worker_3_response", worker_3_response_node)

    workflow.set_entry_point("supervisor")

    workflow.add_conditional_edges(
        "supervisor",
        route_after_supervisor,
        {
            "worker_3_response": "worker_3_response",
            "worker_1_policy": "worker_1_policy",
            "worker_2_data": "worker_2_data",
        },
    )

    workflow.add_conditional_edges(
        "worker_1_policy",
        route_after_policy,
        {
            "worker_2_data": "worker_2_data",
            "worker_3_response": "worker_3_response",
        },
    )

    workflow.add_edge("worker_2_data", "worker_3_response")
    workflow.add_edge("worker_3_response", END)

    return workflow.compile()


def route_after_supervisor(state: ShoppingState) -> str:
    route = state.get("route", {})
    if route.get("status") == "clarification_needed":
        return "worker_3_response"

    needs_policy = route.get("needs_policy", False)
    needs_data = route.get("needs_data", False)

    if needs_policy:
        return "worker_1_policy"
    elif needs_data:
        return "worker_2_data"
    else:
        return "worker_3_response"


def route_after_policy(state: ShoppingState) -> str:
    route = state.get("route", {})
    needs_data = route.get("needs_data", False)
    if needs_data:
        return "worker_2_data"
    else:
        return "worker_3_response"


def supervisor_node(state: ShoppingState) -> dict[str, Any]:
    question = state.get("question", "")
    messages = [
        ("system", SUPERVISOR_PROMPT),
        ("human", question),
    ]
    response = _assistant.model.invoke(messages)
    route = parse_json_response(response.content)

    if not route:
        route = {
            "status": "ok",
            "needs_policy": True,
            "needs_data": True,
            "clarification_question": None,
        }

    return {
        "route": route,
        "trace": [{"node": "supervisor", "output": route}],
    }


def worker_1_policy_node(state: ShoppingState) -> dict[str, Any]:
    question = state.get("question", "")
    hits = _assistant.vector_store.search(question, top_k=_assistant.settings.top_k)

    hits_str = ""
    for i, hit in enumerate(hits):
        hits_str += f"[{i+1}] Source: {hit['citation']}\nContent: {hit['content']}\n\n"

    prompt = POLICY_WORKER_PROMPT.format(context=hits_str)
    messages = [
        ("system", prompt),
        ("human", question),
    ]
    response = _assistant.model.invoke(messages)
    policy_res = parse_json_response(response.content)

    if not policy_res:
        policy_res = {
            "status": "not_found",
            "summary": "Không tìm thấy chính sách phù hợp.",
            "facts": [],
            "citations": [],
        }

    policy_res["retrieved_chunks"] = hits

    return {
        "policy_result": policy_res,
        "trace": [{"node": "worker_1_policy", "output": policy_res}],
    }


def worker_2_data_node(state: ShoppingState) -> dict[str, Any]:
    question = state.get("question", "")
    model_with_tools = _assistant.model.bind_tools(_assistant.tools)

    prompt = DATA_WORKER_PROMPT.format(
        data_context="Chưa thực hiện tra cứu. Hãy gọi các công cụ tra cứu phù hợp."
    )
    messages = [
        ("system", prompt),
        ("human", question),
    ]

    response = model_with_tools.invoke(messages)
    tool_results = []

    if response.tool_calls:
        messages.append(response)
        for tc in response.tool_calls:
            tool_name = tc["name"]
            tool_args = tc["args"]
            tool_fn = None
            for t in _assistant.tools:
                if t.name == tool_name:
                    tool_fn = t
                    break
            if tool_fn:
                res = tool_fn.invoke(tool_args)
                tool_results.append({
                    "tool": tool_name,
                    "args": tool_args,
                    "result": json.loads(res) if isinstance(res, str) else res,
                })
                messages.append({
                    "role": "tool",
                    "name": tool_name,
                    "tool_call_id": tc["id"],
                    "content": str(res),
                })
            else:
                messages.append({
                    "role": "tool",
                    "name": tool_name,
                    "tool_call_id": tc["id"],
                    "content": f"Tool {tool_name} not found.",
                })

        final_resp = _assistant.model.invoke(messages)
        data_res = parse_json_response(final_resp.content)
    else:
        data_res = parse_json_response(response.content)

    if not data_res:
        data_res = {
            "status": "not_found",
            "summary": "Không tìm thấy thông tin tương ứng.",
            "facts": [],
            "missing_fields": [],
            "not_found_entities": [],
        }

    data_res["tool_calls"] = tool_results

    return {
        "data_result": data_res,
        "trace": [{"node": "worker_2_data", "output": data_res}],
    }


def worker_3_response_node(state: ShoppingState) -> dict[str, Any]:
    question = state.get("question", "")
    prompt = RESPONSE_WORKER_PROMPT.format(
        question=question,
        route=json.dumps(state.get("route", {}), ensure_ascii=False),
        policy_result=json.dumps(state.get("policy_result", {}), ensure_ascii=False),
        data_result=json.dumps(state.get("data_result", {}), ensure_ascii=False),
    )
    messages = [
        ("system", prompt),
        ("human", question),
    ]
    response = _assistant.model.invoke(messages)
    final_answer = response.content.strip()

    return {
        "final_answer": final_answer,
        "trace": [{"node": "worker_3_response", "output": {"final_answer": final_answer}}],
    }


"""Project-grounded assistant with offline answers and explicitly selected LLM backends."""
import json
import os
from urllib.request import Request, urlopen


def offline_answer(question, design, metrics):
    q = question.casefold()
    if any(word in q for word in ("thrust", "power", "performance", "feasible", "unsupported", "345", "acceptance")):
        answer = f"Design {design.get('design_id', 'request')} targets {design['target_thrust_N']:g} N."
        if "thrust_N" in design:
            answer += f" The surrogate predicts {design['thrust_N']:.2f} N and {design['power_W']:.1f} W."
        return answer + " " + design.get("reason", "The preview used a smaller fallback and did not pass the conservative threshold.")
    if any(word in q for word in ("data", "model", "validation", "training")):
        return (f"The model is {metrics['selected_model']}. The dataset contains {metrics['rows']:,} wind-tunnel "
                f"observations across {metrics['designs']} design groups. Source scope is {metrics['source_scope']}.")
    if any(word in q for word in ("fusion", "cad", "geometry", "manufactur", "cnc")):
        return ("The CAD workspace shows the exported design ID and provides the section payload, STEP and GLB. "
                "A Fusion archive is available for designs executed in Fusion. Manufacturing is a conceptual review.")
    return ("Ask about the design brief, predicted thrust, data provenance, grouped validation, Fusion files, "
            "or manufacturing review. The Engineering and Motor lab pages show the simulation assumptions.")


def ask(provider, question, design, metrics, history):
    question_lower = question.casefold()
    performance_terms = ("thrust", "shaft power", "predicted power", "feasible", "unsupported", "acceptance")
    if provider == "Project facts" or any(term in question_lower for term in performance_terms):
        return offline_answer(question, design, metrics)
    source = {k: metrics[k] for k in ("rows", "designs", "runs", "selected_model", "source_scope")}
    system = (
        "You are the AeroForge project assistant. Use these project facts and clearly separate experimental labels, "
        "surrogate predictions, and simulations. Never infer validation, manufacturing completion or Fusion execution. "
        "Grouped propeller validation withholds all observations from each test design, including every test run, "
        "to measure generalisation to unseen blade geometries. "
        "Do not report numerical performance values in prose. State when evidence is missing. Facts: "
        + json.dumps({"design": design, "training": source})
    )
    messages = [{"role": "system", "content": system}, *history[-6:], {"role": "user", "content": question}]
    headers = {"Content-Type": "application/json"}
    if provider == "Ollama (local)":
        url = "http://127.0.0.1:11434/api/chat"
        body = {
            "model": os.environ.get("AEROFORGE_OLLAMA_MODEL", "llama3.2:3b"),
            "messages": messages, "stream": False, "options": {"num_predict": 160},
        }
    else:
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise ValueError("The server has no OPENAI_API_KEY configured.")
        url = "https://api.openai.com/v1/chat/completions"
        headers["Authorization"] = f"Bearer {key}"
        body = {"model": os.environ.get("AEROFORGE_OPENAI_MODEL", "gpt-4.1-mini"), "messages": messages}
    request = Request(url, data=json.dumps(body).encode("utf-8"), headers=headers)
    with urlopen(request, timeout=90 if provider == "Ollama (local)" else 45) as response:
        payload = json.load(response)
    return payload["message"]["content"] if provider == "Ollama (local)" else payload["choices"][0]["message"]["content"]

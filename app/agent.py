import json

MODEL = "gemini-3.6-flash"
MAX_STEPS = 12


def run_agent(client, rules, job_text, tool_specs, tool_functions, log):
    next_input = job_text
    previous_id = None
    for step in range(MAX_STEPS):
        reply = client.interactions.create(
            model=MODEL,
            system_instruction=rules,
            tools=tool_specs,
            input=next_input,
            previous_interaction_id=previous_id,
        )
        calls = [s for s in reply.steps if s.type == "function_call"]
        if not calls:
            return {"status": "finished", "message": reply.output_text}
        next_input = []
        for call in calls:
            try:
                output = tool_functions[call.name](**call.arguments)
            except Exception as error:
                output = {"error": str(error)}  # the model sees this and can correct itself
            log(step, call.name, call.arguments, output)
            next_input.append({
                "type": "function_result",
                "name": call.name,
                "call_id": call.id,
                "result": json.dumps(output),
            })
        previous_id = reply.id
    return {"status": "needs_person", "message": "Stopped: too many steps."}

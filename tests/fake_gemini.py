"""A stand-in for the Gemini client. It plays back a fixed list of replies."""
from types import SimpleNamespace


def call(tool, **arguments):
    return SimpleNamespace(type="function_call", id=f"call-{tool}", name=tool, arguments=arguments)


def requirement(fact_id="p1", status="met"):
    return {"name": "Python", "importance": "must", "status": status, "fact_id": fact_id}


def assessment(fact_id="p1", blockers=(), status="met"):
    return call("save_assessment", requirements=[requirement(fact_id, status)],
                blockers=list(blockers))


class FakeGemini:
    """Each reply is a list of calls, a final text, or an error to raise."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []
        self.interactions = self

    def create(self, **request):
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        is_text = isinstance(reply, str)
        return SimpleNamespace(
            id=f"reply-{len(self.requests)}",
            steps=[] if is_text else reply,
            output_text=reply if is_text else None,
        )


class GeminiError(Exception):
    def __init__(self, status_code):
        super().__init__("secret details from the server")
        self.status_code = status_code

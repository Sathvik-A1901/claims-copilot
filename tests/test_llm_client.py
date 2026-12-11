import httpx

from llm.client import OllamaClient


def test_ollama_client_parses_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        return httpx.Response(
            200,
            json={
                "model": "llama3.2",
                "message": {"content": "OK"},
                "prompt_eval_count": 5,
                "eval_count": 1,
            },
        )

    c = OllamaClient(base_url="http://test")
    c._http = httpx.Client(base_url="http://test", transport=httpx.MockTransport(handler))
    r = c.chat("sys", "say OK")
    assert r.text == "OK" and r.prompt_tokens == 5

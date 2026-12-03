"""Small private HTTP client and forecast ownership for the Streamlit monitor."""

from hashlib import sha256
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4


def _request(url, token, method, payload=None):
    if not url or not token:
        raise ValueError("GAME_MONITOR_SERVICE_URL and GAME_MONITOR_API_TOKEN are required")
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(url.rstrip("/") + "/forecast", data=body, method=method,
                      headers={"Authorization": f"Bearer {token}",
                               "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=3) as response:
            return json.load(response)
    except HTTPError as error:
        try:
            detail = json.load(error).get("error", error.reason)
        except (ValueError, AttributeError):
            detail = error.reason
        raise ValueError(f"Monitor service rejected request: {detail}") from error
    except URLError as error:
        raise ConnectionError(f"Monitor service unavailable: {error.reason}") from error
    except TimeoutError as error:
        raise ConnectionError("Monitor service timed out") from error


def post_forecast(url, token, payload):
    return _request(url, token, "POST", payload)


def get_forecast(url, token):
    return _request(url, token, "GET")


def update_forecast(session, request, send, receive):
    """Submit once per state/scenario and return only its matching result."""
    signature = json.dumps(request, sort_keys=True, separators=(",", ":"))
    client_id = session.setdefault("forecast_client_id", uuid4().hex)
    request_id = f"{client_id}:{sha256(signature.encode('utf-8')).hexdigest()}"
    if session.get("forecast_request_key") != signature:
        session.pop("forecast_owner", None)
        session.pop("forecast_request_key", None)
        try:
            submitted = send({**request, "request_id": request_id})
            revision = submitted["revision"]
            if submitted.get("request_id") != request_id:
                raise ValueError("Monitor service acknowledged a different request")
        except (ConnectionError, ValueError, KeyError, TypeError) as error:
            return dict(status="failed", error=str(error), state_index=request["state_index"])
        session["forecast_request_key"] = signature
        session["forecast_owner"] = revision
        session["forecast_request_id"] = request_id
    try:
        response = receive()
    except (ConnectionError, ValueError) as error:
        return dict(status="pending", error=str(error), state_index=request["state_index"])
    same_request = (response.get("revision") == session["forecast_owner"]
                    and response.get("request_id") == session["forecast_request_id"]
                    and response.get("state_index") == request["state_index"]
                    and response.get("game_id") == request["game_id"]
                    and response.get("model_version") == request["model_version"])
    if not same_request:
        return dict(status="pending", state_index=request["state_index"],
                    error="Waiting for this possession's forecast")
    if response.get("status") == "ready" and not response.get("result"):
        return dict(status="failed", state_index=request["state_index"],
                    error="Monitor service returned an empty forecast")
    return response

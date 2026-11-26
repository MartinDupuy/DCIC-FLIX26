import asyncio
import json
import os
from collections.abc import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flix_common.contracts.state import SystemPhase
from flix_common.logger import setup_logger
from state_machine import CatalogStateMachine

RECOMMENDER_URL = os.getenv("RECOMMENDER_URL", "http://recommender-service:8000")
logger = setup_logger("catalog-service.probe")


def fetch_recommender_ready(url: str = RECOMMENDER_URL, timeout: float = 2.0) -> bool:
    """Consulta el endpoint /health del recomendador y verifica details.status == 'ready'."""
    endpoint = f"{url.rstrip('/')}/health"
    req = Request(endpoint, headers={"Accept": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            details = data.get("details")
            return isinstance(details, dict) and details.get("status") == "ready"
    except (HTTPError, URLError, OSError, ValueError, TypeError, AttributeError):
        return False


async def watch_recommender(
    state_machine: CatalogStateMachine,
    fetch: Callable[[], bool] = fetch_recommender_ready,
    interval_s: float = 3.0,
) -> None:
    """Sondea al recomendador mientras la fase sea INDEXING hasta confirmar que está listo."""
    while True:
        state = state_machine.get_state()
        if state.phase == SystemPhase.READY or state.recommender_ready:
            return
        if state.phase == SystemPhase.INDEXING:
            try:
                is_ready = await asyncio.to_thread(fetch)
            except Exception:
                is_ready = False
            if is_ready:
                state_machine.on_recommender_ready()
                logger.info("Estado del recomendador reconciliado vía sondeo HTTP: ready")
                return
        await asyncio.sleep(interval_s)

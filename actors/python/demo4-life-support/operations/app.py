import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Annotated

from aiohttp import ClientError
from dapr.actor import ActorId, ActorProxy
from dapr.actor.runtime.config import ActorRuntimeConfig
from dapr.actor.runtime.runtime import ActorRuntime
from dapr.clients.exceptions import DaprInternalError
from dapr.ext.fastapi import DaprActor
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from actors import LifeSupport, LifeSupportInterface

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("operations")


# Fields are snake_case in Python and camelCase in JSON (deck_id <-> deckId).
class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, validate_by_name=True)


# The field order is the JSON key order.
class DeckView(CamelModel):
    deck_id: str
    air_checks: int
    scrubber_cycles: int


# Deck IDs are lowercase letters, digits and dashes, at most 32 characters. fullmatch ends the
# match at the very end; "$" would also accept a trailing newline.
ID_PATTERN = re.compile(r"[a-z0-9-]{1,32}")


def valid_id(deck_id: str) -> bool:
    return ID_PATTERN.fullmatch(deck_id) is not None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # DaprActor adds the routes the sidecar calls (/dapr/config, /actors/...) to this FastAPI
    # app. Registering the type tells the sidecar that this app hosts LifeSupport actors.
    actors = DaprActor(app)
    await actors.register_actor(LifeSupport)
    # Dapr deactivates a deck that has had no calls for 15 seconds. Its state stays in the store.
    # When an actor moves to another app instance, Dapr waits up to 10 seconds for its running
    # call to finish before it moves it.
    ActorRuntime.set_actor_config(
        ActorRuntimeConfig(
            actor_idle_timeout=timedelta(seconds=15),
            drain_ongoing_call_timeout=timedelta(seconds=10),
            drain_rebalanced_actors=True,
        )
    )
    yield


app = FastAPI(lifespan=lifespan)


# There is no LifeSupport() here. The proxy only names the actor type and the ID, and Dapr
# finds (or activates) that actor and sends it the call.
class Decks:
    def get(self, deck_id: str) -> LifeSupportInterface:
        return ActorProxy.create("LifeSupport", ActorId(deck_id), LifeSupportInterface)


def get_decks() -> Decks:
    return Decks()


DecksDep = Annotated[Decks, Depends(get_decks)]


# One handler turns any failed actor call into the error body, so the endpoints only describe
# the happy path. An actor call that Dapr answers with an error (the actor raised, the actor
# type is unknown) raises DaprHttpError, a subclass of DaprInternalError. A sidecar that is down
# raises aiohttp's ClientError instead, handled below.
@app.exception_handler(DaprInternalError)
async def actor_call_failed(_: Request, error: DaprInternalError) -> JSONResponse:
    log.warning("operations actor call failed: %s", error.message)
    return JSONResponse({"error": "ACTOR_CALL_FAILED"}, status_code=500)


# With the sidecar down there is no Dapr answer at all: the proxy cannot connect, and aiohttp
# raises a ClientError (ClientConnectorError) instead of a DaprInternalError. It gets the same
# error body.
@app.exception_handler(ClientError)
async def sidecar_unreachable(_: Request, error: ClientError) -> JSONResponse:
    log.warning("operations actor call failed: %s", error)
    return JSONResponse({"error": "ACTOR_CALL_FAILED"}, status_code=500)


# 202: the work happens later, when the timer and the reminder fire.
@app.post("/life-support/{deck_id}/start", status_code=202)
async def start(deck_id: str, decks: DecksDep):
    if not valid_id(deck_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)

    # The actor registers its own timer and reminder.
    await decks.get(deck_id).start()
    return Response(status_code=202)


@app.post("/life-support/{deck_id}/stop", status_code=204)
async def stop(deck_id: str, decks: DecksDep):
    if not valid_id(deck_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)

    await decks.get(deck_id).stop()
    return Response(status_code=204)


@app.get("/life-support/{deck_id}", response_model=DeckView, response_model_by_alias=True)
async def get_deck(deck_id: str, decks: DecksDep):
    if not valid_id(deck_id):
        return JSONResponse({"error": "INVALID_ID"}, status_code=400)

    # The counters are actor state, so they survive a restart of the app.
    status = await decks.get(deck_id).get_status()
    return DeckView(
        deck_id=deck_id,
        air_checks=status["airChecks"],
        scrubber_cycles=status["scrubberCycles"],
    )

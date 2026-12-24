import os
import re
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Shardly API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://hmr-abood.github.io",
        "http://localhost:8000",
        "http://127.0.0.1:5500",
    ],
    allow_credentials=False,
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
)

MOJANG_PROFILE_URL = "https://api.mojang.com/users/profiles/minecraft/{}"
HYPIXEL_PROFILES_URL = "https://api.hypixel.net/v2/skyblock/profiles"
HYPIXEL_PLAYER_URL = "https://api.hypixel.net/v2/player"


@app.get("/")
async def root() -> dict[str, str]:
    return {"service": "Shardly API", "status": "online", "docs": "/docs"}


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/uuid/{username}")
async def username_to_uuid(username: str) -> dict[str, str]:
    if not re.fullmatch(r"[A-Za-z0-9_]{1,16}", username):
        raise HTTPException(status_code=400, detail="Invalid Minecraft username.")

    async with httpx.AsyncClient(timeout=12.0) as client:
        try:
            response = await client.get(MOJANG_PROFILE_URL.format(username))
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Mojang lookup is temporarily unavailable.")

    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="Minecraft username was not found.")
    if response.status_code == 429:
        raise HTTPException(status_code=503, detail="Mojang lookup is rate limited. Try again shortly.")
    if response.is_error:
        raise HTTPException(status_code=502, detail="Mojang username lookup failed.")

    data = response.json()
    return {"username": data.get("name", username), "uuid": data["id"]}


@app.get("/api/profiles/{player_uuid}")
async def get_skyblock_profiles(player_uuid: str) -> dict[str, Any]:
    normalized_uuid = player_uuid.replace("-", "")
    if not re.fullmatch(r"[0-9a-fA-F]{32}", normalized_uuid):
        raise HTTPException(status_code=400, detail="Invalid player UUID.")

    api_key = os.getenv("HYPIXEL_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Hypixel API key is not configured on the Shardly backend.",
        )

    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            response = await client.get(
                HYPIXEL_PROFILES_URL,
                params={"uuid": normalized_uuid},
                headers={"API-Key": api_key},
            )
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Hypixel API is temporarily unreachable.")

    if response.status_code == 403:
        raise HTTPException(status_code=502, detail="Hypixel rejected the API key. Check the Render environment variable.")
    if response.status_code == 429:
        raise HTTPException(status_code=429, detail="Hypixel API rate limit reached. Try again shortly.")
    if response.is_error:
        raise HTTPException(status_code=502, detail=f"Hypixel API returned HTTP {response.status_code}.")

    payload = response.json()
    if not payload.get("success"):
        raise HTTPException(status_code=502, detail=payload.get("cause", "Hypixel profile lookup failed."))

    return payload


@app.get("/api/player/{player_uuid}")
async def get_player_rank(player_uuid: str) -> dict[str, Any]:
    """Return the small set of Hypixel identity and rank fields Shardly needs."""
    normalized_uuid = player_uuid.replace("-", "")
    if not re.fullmatch(r"[0-9a-fA-F]{32}", normalized_uuid):
        raise HTTPException(status_code=400, detail="Invalid player UUID.")

    api_key = os.getenv("HYPIXEL_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Hypixel API key is not configured on the Shardly backend.",
        )

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            response = await client.get(
                HYPIXEL_PLAYER_URL,
                params={"uuid": normalized_uuid},
                headers={"API-Key": api_key},
            )
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Hypixel player lookup is temporarily unreachable.")

    if response.status_code == 403:
        raise HTTPException(status_code=502, detail="Hypixel rejected the API key. Check the Render environment variable.")
    if response.status_code == 429:
        raise HTTPException(status_code=429, detail="Hypixel API rate limit reached. Try again shortly.")
    if response.is_error:
        raise HTTPException(status_code=502, detail=f"Hypixel API returned HTTP {response.status_code}.")

    payload = response.json()
    if not payload.get("success"):
        raise HTTPException(status_code=502, detail=payload.get("cause", "Hypixel player lookup failed."))

    player = payload.get("player")
    if not isinstance(player, dict):
        return {"success": True, "player": None}

    allowed_fields = (
        "uuid",
        "displayname",
        "rank",
        "packageRank",
        "newPackageRank",
        "monthlyPackageRank",
        "rankPlusColor",
        "monthlyRankColor",
        "prefix",
    )
    return {
        "success": True,
        "player": {key: player[key] for key in allowed_fields if key in player},
    }

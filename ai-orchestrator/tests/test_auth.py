"""Token verification (FR-01, R8) and the JWKS cache (R5)."""

import asyncio
from uuid import UUID

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from helpers import ALICE, KID, StaticKeys, token

from app.auth.dependency import TokenVerifier
from app.auth.jwks import JwksCache
from app.errors import Unauthenticated

pytestmark = pytest.mark.anyio


def verifier() -> TokenVerifier:
    return TokenVerifier(StaticKeys(), issuer="business-api", audience="ai-support")


async def test_valid_token_returns_principal_from_sub():
    p = await verifier().verify(token())
    assert p.sub == ALICE
    assert p.roles == frozenset({"CUSTOMER"})


_OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(lambda: token(aud="other-app"), id="wrong audience"),
        pytest.param(lambda: token(iss="evil"), id="wrong issuer"),
        pytest.param(lambda: token(exp=1), id="expired"),
        pytest.param(lambda: token(exp=None), id="no exp"),
        pytest.param(lambda: token(iat=None), id="no iat"),
        pytest.param(lambda: token(sub="alice"), id="sub not a uuid"),
        pytest.param(lambda: token(roles=None), id="no roles"),
        pytest.param(lambda: token(key=_OTHER_KEY), id="signed by another key"),
        pytest.param(lambda: token(kid="unknown"), id="unknown kid"),
        pytest.param(
            lambda: jwt.encode(
                {
                    "sub": str(ALICE),
                    "roles": ["CUSTOMER"],
                    "iss": "business-api",
                    "aud": "ai-support",
                    "iat": 1,
                    "exp": 9999999999,
                },
                "secret",
                algorithm="HS256",
                headers={"kid": KID},
            ),
            id="HS256",
        ),
        pytest.param(lambda: "not.a.token", id="garbage"),
    ],
)
async def test_token_wrong_audience_hs256_or_missing_exp_returns_401(bad):
    with pytest.raises(Unauthenticated):
        await verifier().verify(bad())


async def test_unknown_kid_refetches_at_most_once_per_minute():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True) | {"kid": "k1"}
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx2.Response(200, json={"keys": [jwk]})

    now = [1000.0]
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        cache = JwksCache("http://biz/.well-known/jwks.json", http, clock=lambda: now[0])
        assert await cache.key("k1") is not None
        for _ in range(50):  # a flood of made-up kids
            assert await cache.key("made-up") is None
        assert len(calls) == 1
        now[0] += 61
        await cache.key("made-up")
        assert len(calls) == 2


async def test_jwks_down_at_startup_retries_soon_then_recovers():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True) | {"kid": "k1"}
    up = [False]

    def handler(request):
        if not up[0]:
            return httpx2.Response(503)
        return httpx2.Response(200, json={"keys": [jwk]})

    now = [0.0]
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        cache = JwksCache("http://biz/jwks", http, clock=lambda: now[0])
        assert await cache.key("k1") is None
        up[0] = True
        now[0] += 6  # business-api finished starting
        assert await cache.key("k1") is not None


def test_static_key_helper_matches_pem_roundtrip():
    # Guards the helper itself: the verifier must see an RSA public key.
    pem = StaticKeys()._key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    assert pem.startswith(b"-----BEGIN PUBLIC KEY-----")
    assert isinstance(ALICE, UUID)


def _ticking_clock(start: float):
    """Each read moves time on by 1 ms, as on a real server, so "now" differs per request."""
    t = [start]

    def clock():
        t[0] += 0.001
        return t[0]

    return clock, t


async def test_stale_keys_concurrent_requests_refresh_once():
    """R5: a burst at TTL expiry makes one JWKS fetch, not one per request."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True) | {"kid": "k1"}
    calls = []

    async def handler(request):
        calls.append(request.url.path)
        await asyncio.sleep(0.05)
        return httpx2.Response(200, json={"keys": [jwk]})

    clock, t = _ticking_clock(0.0)
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        cache = JwksCache("http://biz/jwks", http, clock=clock)
        assert await cache.key("k1") is not None
        t[0] += 301  # past the 300 s TTL
        keys = await asyncio.gather(*(cache.key("k1") for _ in range(10)))
        assert all(k is not None for k in keys)  # stale keys keep working meanwhile
        assert len(calls) == 2


async def test_stale_keys_with_jwks_down_refetch_at_most_every_5s():
    """business-api down after the TTL: keep serving the old keys, don't refetch per request."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True) | {"kid": "k1"}
    up = [True]
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx2.Response(200, json={"keys": [jwk]}) if up[0] else httpx2.Response(503)

    clock, t = _ticking_clock(0.0)
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        cache = JwksCache("http://biz/jwks", http, clock=clock)
        await cache.key("k1")
        up[0] = False
        t[0] += 301
        for _ in range(20):
            assert await cache.key("k1") is not None
        assert len(calls) == 2
        t[0] += 6
        await cache.key("k1")
        assert len(calls) == 3

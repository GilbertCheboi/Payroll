"""Configured approximate labels only; provider calls happen in durable jobs."""

import hashlib
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from django.conf import settings
from django.core.cache import cache
from .attendance_models import AttendanceEvent
from .operations_exceptions import DeferredOperationsJob


def configured_provider():
    from urllib.parse import urlparse

    provider = getattr(settings, "ATTENDANCE_GEOCODING_PROVIDER", "")
    base = getattr(settings, "ATTENDANCE_GEOCODING_URL", "").rstrip("/")
    parsed = urlparse(base)
    # Administrators configure their privately operated service. Never send employee
    # coordinates to the public OSMF endpoint, including its aliases or subdomains.
    host = (parsed.hostname or "").lower().rstrip(".")
    if (
        provider != "private_osm"
        or not host
        or parsed.scheme not in ("https", "http")
        or host == "openstreetmap.org"
        or host.endswith(".openstreetmap.org")
        or not getattr(settings, "ATTENDANCE_GEOCODING_USER_AGENT", "")
    ):
        return None
    return base


def provider_lookup(latitude, longitude):
    from math import asin, cos, radians, sin, sqrt, isfinite

    base = configured_provider()
    if not base:
        raise RuntimeError("geocoder_unconfigured")
    agent = settings.ATTENDANCE_GEOCODING_USER_AGENT

    def reverse(layer):
        query = urlencode(
            {
                "format": "jsonv2",
                "lat": latitude,
                "lon": longitude,
                "zoom": 18,
                "addressdetails": 1,
                "namedetails": 1,
                "layer": layer,
            }
        )
        with urlopen(
            Request(base + "/reverse?" + query, headers={"User-Agent": agent}),
            timeout=15,
        ) as response:
            data = json.load(response)
        if not isinstance(data, dict):
            raise RuntimeError("geocoder_unavailable")
        if "error" in data and data.get("error") != "Unable to geocode":
            raise RuntimeError("geocoder_unavailable")
        return data

    data = reverse("address")
    poi = reverse("poi")
    address = data.get("address", {})
    landmark = ""
    try:
        plat, plon = float(poi["lat"]), float(poi["lon"])
        if (
            not isfinite(plat)
            or not isfinite(plon)
            or not -90 <= plat <= 90
            or not -180 <= plon <= 180
        ):
            raise ValueError
        a, b, c, d = map(radians, [latitude, longitude, plat, plon])
        distance = (
            2
            * 6371000
            * asin(
                sqrt(
                    min(
                        1,
                        sin((a - c) / 2) ** 2 + cos(a) * cos(c) * sin((b - d) / 2) ** 2,
                    )
                )
            )
        )
        if distance <= 500:
            landmark = str(
                poi.get("name") or poi.get("namedetails", {}).get("name", "")
            )[:250]
    except (ValueError, KeyError, TypeError):
        pass
    return {
        "location_label": str(data.get("display_name", ""))[:500],
        "landmark": landmark,
        "area": str(
            address.get("road")
            or address.get("suburb")
            or address.get("town")
            or address.get("city")
            or ""
        )[:250],
        "provider": "private_osm",
        "attribution": "© OpenStreetMap contributors (ODbL)",
        "approximate": True,
    }


def enrich_event(payload):
    item = AttendanceEvent.objects.filter(pk=payload.get("event_id")).first()
    if not item or item.latitude is None:
        return "processed"
    if item.geocode_status == "enriched":
        return "processed"
    provider = getattr(settings, "ATTENDANCE_GEOCODING_PROVIDER", "")
    if not configured_provider():
        AttendanceEvent.objects.filter(pk=item.pk).update(geocode_status="unconfigured")
        return "processed"
    digest = hashlib.sha256(
        f"{provider}:{configured_provider()}:{item.latitude:.5f}:{item.longitude:.5f}".encode()
    ).hexdigest()
    key = "attendance-geocode:" + digest
    result = cache.get(key)
    try:
        if result is None:
            if not cache.add(
                "attendance-geocode-throttle:" + provider,
                True,
                timeout=max(
                    1, getattr(settings, "ATTENDANCE_GEOCODING_INTERVAL_SECONDS", 1)
                ),
            ):
                raise DeferredOperationsJob(
                    getattr(settings, "ATTENDANCE_GEOCODING_INTERVAL_SECONDS", 1)
                )
            result = provider_lookup(item.latitude, item.longitude)
            cache.set(
                key,
                result,
                timeout=getattr(settings, "ATTENDANCE_GEOCODING_CACHE_SECONDS", 86400),
            )
        AttendanceEvent.objects.filter(pk=item.pk).update(
            **result, geocode_status="enriched"
        )
    except DeferredOperationsJob:
        raise
    except Exception:
        AttendanceEvent.objects.filter(pk=item.pk).update(
            geocode_status="unavailable", provider=provider
        )
        raise RuntimeError("geocoder_unavailable") from None
    return "processed"

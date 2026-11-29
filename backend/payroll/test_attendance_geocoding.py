import json
from unittest.mock import patch
from django.test import SimpleTestCase, override_settings
from .geocoding import provider_lookup


class GeocodingProviderTests(SimpleTestCase):
    @override_settings(
        ATTENDANCE_GEOCODING_PROVIDER="private_osm",
        ATTENDANCE_GEOCODING_URL="https://nominatim.openstreetmap.org",
        ATTENDANCE_GEOCODING_USER_AGENT="payroll",
    )
    def test_public_nominatim_rejects_employee_coordinates_before_network(self):
        with patch("payroll.geocoding.urlopen") as network:
            with self.assertRaises(RuntimeError):
                provider_lookup(-1.4, 36.9)
            network.assert_not_called()

    @override_settings(
        ATTENDANCE_GEOCODING_PROVIDER="private_osm",
        ATTENDANCE_GEOCODING_URL="https://maps.internal.example",
        ATTENDANCE_GEOCODING_USER_AGENT="payroll",
    )
    def test_private_provider_returns_real_approximate_address_and_nearby_poi(self):
        def network(request, timeout):
            from io import BytesIO

            self.assertEqual(timeout, 15)
            self.assertTrue(
                request.full_url.startswith("https://maps.internal.example/reverse?")
            )
            data = {
                "display_name": "Provider area",
                "address": {"road": "Provider street"},
            }
            if "layer=poi" in request.full_url:
                data = {"name": "Provider landmark", "lat": "-1.4001", "lon": "36.9001"}
            return BytesIO(json.dumps(data).encode())

        with patch("payroll.geocoding.urlopen", side_effect=network):
            result = provider_lookup(-1.4, 36.9)
        self.assertEqual(result["landmark"], "Provider landmark")
        self.assertEqual(result["area"], "Provider street")
        self.assertTrue(result["approximate"])
        self.assertEqual(result["provider"], "private_osm")

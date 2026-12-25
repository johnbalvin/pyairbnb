import threading
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from curl_cffi import requests

import pyairbnb.price as price


def price_response(
    *,
    discounted_price: str = "$100",
    original_price: str = "$120",
) -> dict:
    return {
        "data": {
            "presentation": {
                "stayProductDetailPage": {
                    "sections": {
                        "sections": [
                            {
                                "sectionId": "BOOK_IT_SIDEBAR",
                                "section": {
                                    "structuredDisplayPrice": {
                                        "primaryLine": {
                                            "discountedPrice": discounted_price,
                                            "originalPrice": original_price,
                                            "qualifier": {"kind": "nightly"},
                                        },
                                        "explanationData": {
                                            "priceDetails": [
                                                {
                                                    "items": [
                                                        {
                                                            "description": "2 nights",
                                                            "priceString": original_price,
                                                        }
                                                    ]
                                                }
                                            ]
                                        },
                                    }
                                },
                            }
                        ],
                        "metadata": {},
                    }
                }
            }
        }
    }


def mock_response(payload: dict, status_code: int = 200) -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


def mock_session(*responses: MagicMock) -> MagicMock:
    session = MagicMock()
    session.__enter__.return_value = session
    session.__exit__.return_value = False
    session.post.side_effect = list(responses)
    return session


class PriceRequestTests(unittest.TestCase):
    def setUp(self):
        self.check_in = date(2027, 1, 10)
        self.check_out = date(2027, 1, 12)

    @patch("pyairbnb.price._new_p3_impression_id", return_value="p3-test")
    def test_build_query_variables_uses_the_new_request_schema(self, _):
        variables = price._build_query_variables(
            room_id="123",
            check_in=self.check_in,
            check_out=self.check_out,
            adults=2,
        )

        self.assertEqual(
            variables["dateRange"],
            {"startDate": "2027-01-10", "endDate": "2027-01-12"},
        )
        self.assertEqual(variables["guestCounts"], {"numberOfAdults": 2})
        self.assertEqual(variables["p3ImpressionId"], "p3-test")
        self.assertTrue(variables["includeGpBookItFragment"])
        self.assertTrue(variables["includeGpMetadataFragment"])
        self.assertNotIn("displayExtensions", variables["pdpSectionsRequest"])
        self.assertNotIn("dateRange", variables["pdpSectionsRequest"])

    def test_get_posts_json_and_preserves_the_public_shape(self):
        session = mock_session(mock_response(price_response()))

        with patch("pyairbnb.price.requests.Session", return_value=session):
            result = price.get(
                room_id="123",
                check_in=self.check_in,
                check_out=self.check_out,
                currency="CAD",
                api_key="key",
                cookies=None,
                timeout=10,
            )

        self.assertEqual(result["main"]["price"], "$100")
        self.assertEqual(result["main"]["originalPrice"], "$120")
        self.assertEqual(result["main"]["details"], {"2 nights": "$120"})
        session.cookies.update.assert_not_called()

        request = session.post.call_args
        self.assertIn("currency=CAD", request.kwargs["url"])
        self.assertEqual(
            request.kwargs["json"]["operationName"], "StaysPdpSections"
        )
        self.assertEqual(
            request.kwargs["json"]["variables"]["dateRange"]["startDate"],
            "2027-01-10",
        )

    def test_invalid_hash_response_refreshes_hash_and_retries_once(self):
        new_hash = "a" * 64
        session = mock_session(
            mock_response({"errors": [{"message": "bad hash"}]}),
            mock_response(price_response()),
        )

        with (
            patch.object(price, "PERSISTED_QUERY_HASH", "0" * 64),
            patch(
                "pyairbnb.price.fetch_pdp_sections_hash", return_value=new_hash
            ) as fetch_hash,
            patch("pyairbnb.price.requests.Session", return_value=session),
        ):
            result = price.get(
                room_id="123",
                check_in=self.check_in,
                check_out=self.check_out,
                api_key="key",
                timeout=10,
            )
            self.assertEqual(price.PERSISTED_QUERY_HASH, new_hash)

        self.assertEqual(result["main"]["price"], "$100")
        self.assertEqual(session.post.call_count, 2)
        self.assertIn(new_hash, session.post.call_args.kwargs["url"])
        fetch_hash.assert_called_once()

    def test_missing_main_price_is_an_error_after_refresh(self):
        payload = price_response()
        payload["data"]["presentation"]["stayProductDetailPage"]["sections"][
            "sections"
        ] = []
        session = mock_session(
            mock_response(payload),
            mock_response(payload),
        )

        with (
            patch.object(price, "PERSISTED_QUERY_HASH", "0" * 64),
            patch(
                "pyairbnb.price.fetch_pdp_sections_hash", return_value="b" * 64
            ),
            patch("pyairbnb.price.requests.Session", return_value=session),
            self.assertRaisesRegex(RuntimeError, "no BOOK_IT_SIDEBAR price"),
        ):
            price.get(
                room_id="123",
                check_in=self.check_in,
                check_out=self.check_out,
                api_key="key",
                timeout=10,
            )

        self.assertEqual(session.post.call_count, 2)

    def test_network_error_is_not_mistaken_for_a_stale_hash(self):
        session = mock_session()
        session.post.side_effect = requests.exceptions.Timeout("timed out")

        with (
            patch(
                "pyairbnb.price.fetch_pdp_sections_hash"
            ) as fetch_hash,
            patch("pyairbnb.price.requests.Session", return_value=session),
            self.assertRaises(requests.exceptions.Timeout),
        ):
            price.get(
                room_id="123",
                check_in=self.check_in,
                check_out=self.check_out,
                api_key="key",
                timeout=10,
            )

        self.assertEqual(session.post.call_count, 1)
        fetch_hash.assert_not_called()

    def test_unavailable_listing_does_not_retry(self):
        payload = price_response()
        sidebar = payload["data"]["presentation"]["stayProductDetailPage"][
            "sections"
        ]["sections"][0]
        sidebar["section"]["localizedUnavailabilityMessage"] = "Not available"
        session = mock_session(mock_response(payload))

        with (
            patch(
                "pyairbnb.price.fetch_pdp_sections_hash"
            ) as fetch_hash,
            patch("pyairbnb.price.requests.Session", return_value=session),
            self.assertRaisesRegex(price.UnavailableError, "Not available"),
        ):
            price.get(
                room_id="123",
                check_in=self.check_in,
                check_out=self.check_out,
                api_key="key",
                timeout=10,
            )

        self.assertEqual(session.post.call_count, 1)
        fetch_hash.assert_not_called()

    def test_concurrent_stale_hash_refreshes_once(self):
        old_hash = "0" * 64
        new_hash = "c" * 64
        barrier = threading.Barrier(4)
        results = []

        def fake_post(url, **kwargs):
            if old_hash in url:
                barrier.wait(timeout=5)
                return mock_response({"errors": [{"message": "bad hash"}]})
            return mock_response(price_response())

        def make_session():
            session = MagicMock()
            session.__enter__.return_value = session
            session.__exit__.return_value = False
            session.post.side_effect = fake_post
            return session

        with (
            patch.object(price, "PERSISTED_QUERY_HASH", old_hash),
            patch(
                "pyairbnb.price.fetch_pdp_sections_hash", return_value=new_hash
            ) as fetch_hash,
            patch("pyairbnb.price.requests.Session", side_effect=make_session),
        ):
            threads = [
                threading.Thread(
                    target=lambda: results.append(
                        price.get(
                            room_id="123",
                            check_in=self.check_in,
                            check_out=self.check_out,
                            api_key="key",
                            timeout=10,
                        )
                    )
                )
                for _ in range(4)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=5)

            self.assertEqual(price.PERSISTED_QUERY_HASH, new_hash)

        self.assertEqual(len(results), 4)
        self.assertTrue(all(r["main"]["price"] == "$100" for r in results))
        fetch_hash.assert_called_once()

    def test_concurrent_failed_hash_refresh_attempts_once(self):
        old_hash = "0" * 64
        barrier = threading.Barrier(4)
        errors = []

        def fake_post(url, **kwargs):
            barrier.wait(timeout=5)
            return mock_response({"errors": [{"message": "bad hash"}]})

        def make_session():
            session = MagicMock()
            session.__enter__.return_value = session
            session.__exit__.return_value = False
            session.post.side_effect = fake_post
            return session

        def call():
            try:
                price.get(
                    room_id="123",
                    check_in=self.check_in,
                    check_out=self.check_out,
                    api_key="key",
                    timeout=10,
                )
            except Exception as error:
                errors.append(error)

        with (
            patch.object(price, "PERSISTED_QUERY_HASH", old_hash),
            patch(
                "pyairbnb.price.fetch_pdp_sections_hash",
                side_effect=RuntimeError("bundle unavailable"),
            ) as fetch_hash,
            patch("pyairbnb.price.requests.Session", side_effect=make_session),
        ):
            threads = [threading.Thread(target=call) for _ in range(4)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=5)

        self.assertEqual(len(errors), 4)
        self.assertTrue(all("bad hash" in str(error) for error in errors))
        fetch_hash.assert_called_once()

    def test_later_request_retries_refresh_after_failure(self):
        old_hash = "0" * 64
        new_hash = "c" * 64
        session = mock_session()

        def fake_post(url, **kwargs):
            if old_hash in url:
                return mock_response({"errors": [{"message": "bad hash"}]})
            return mock_response(price_response())

        session.post.side_effect = fake_post
        with (
            patch.object(price, "PERSISTED_QUERY_HASH", old_hash),
            patch(
                "pyairbnb.price.fetch_pdp_sections_hash",
                side_effect=[RuntimeError("temporary outage"), new_hash],
            ) as fetch_hash,
            patch("pyairbnb.price.requests.Session", return_value=session),
        ):
            with self.assertRaisesRegex(RuntimeError, "bad hash"):
                price.get(
                    room_id="123",
                    check_in=self.check_in,
                    check_out=self.check_out,
                    api_key="key",
                    timeout=10,
                )
            result = price.get(
                room_id="123",
                check_in=self.check_in,
                check_out=self.check_out,
                api_key="key",
                timeout=10,
            )

        self.assertEqual(result["main"]["price"], "$100")
        self.assertEqual(fetch_hash.call_count, 2)

    def test_unchanged_hash_skips_duplicate_retry(self):
        same_hash = "0" * 64
        session = mock_session(
            mock_response({"errors": [{"message": "Sorry, something went wrong."}]})
        )

        with (
            patch.object(price, "PERSISTED_QUERY_HASH", same_hash),
            patch(
                "pyairbnb.price.fetch_pdp_sections_hash", return_value=same_hash
            ) as fetch_hash,
            patch("pyairbnb.price.requests.Session", return_value=session),
            self.assertRaisesRegex(RuntimeError, "Sorry, something went wrong."),
        ):
            price.get(
                room_id="123",
                check_in=self.check_in,
                check_out=self.check_out,
                api_key="key",
                timeout=10,
            )

        self.assertEqual(session.post.call_count, 1)
        fetch_hash.assert_called_once()

    def test_parse_price_response_reads_undiscounted_primary_line_price(self):
        payload = {
            "data": {
                "presentation": {
                    "stayProductDetailPage": {
                        "sections": {
                            "sections": [
                                {
                                    "sectionId": "BOOK_IT_SIDEBAR",
                                    "section": {
                                        "structuredDisplayPrice": {
                                            "primaryLine": {
                                                "__typename": "QualifiedDisplayPriceLine",
                                                "price": "$682\xa0CAD",
                                                "qualifier": "for 4 nights",
                                            },
                                            "explanationData": {
                                                "priceDetails": [
                                                    {
                                                        "items": [
                                                            {
                                                                "description": "4 nights x $170.36\xa0CAD",
                                                                "priceString": "$681.44\xa0CAD",
                                                            }
                                                        ]
                                                    }
                                                ]
                                            },
                                        }
                                    },
                                }
                            ],
                            "metadata": {},
                        }
                    }
                }
            }
        }

        parsed = price._parse_price_response(payload)

        self.assertEqual(parsed["main"]["price"], "$682\xa0CAD")
        self.assertIsNone(parsed["main"]["discountedPrice"])
        self.assertIsNone(parsed["main"]["originalPrice"])
        self.assertEqual(parsed["main"]["qualifier"], "for 4 nights")

    def test_build_headers_derives_referer_from_base_url(self):
        with patch.object(
            price, "BASE_URL", "https://www.airbnb.ca/api/v3/StaysPdpSections"
        ):
            headers = price._build_headers("key", None)

        self.assertEqual(headers["Referer"], "https://www.airbnb.ca/")

        explicit = price._build_headers("key", None, referer="https://custom.example/")
        self.assertEqual(explicit["Referer"], "https://custom.example/")


if __name__ == "__main__":
    unittest.main()

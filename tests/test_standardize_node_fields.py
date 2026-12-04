import base64
import unittest

from pyairbnb import standardize


def encode_id(prefix, value):
    return base64.b64encode(f"{prefix}:{value}".encode()).decode()


def node_meta():
    return {
        "data": {
            "presentation": {
                "stayProductDetailPage": {
                    "sections": {
                        "metadata": {"__typename": "PdpMetadata", "errorData": None},
                        "sections": [],
                    }
                }
            },
            "node": {
                "spaceType": "ENTIRE_HOME",
                "personCapacity": 4,
                "description": {
                    "name": {
                        "localizedStringWithTranslationPreference": "Fallback title"
                    }
                },
                "cohosts": [
                    {
                        "id": encode_id("ContextualUser", 456),
                        "displayFirstName": "Alex",
                    }
                ],
                "contextualizedGuestFavorites": {"isGuestFavorite": True},
                "pdpPresentation": {
                    "title": {
                        "content": {
                            "localizedStringWithTranslationPreference": "Modern apartment"
                        }
                    },
                    "hostInfo": {
                        "passportData": {
                            "userId": encode_id("DemandUser", 123),
                            "name": "Host Name",
                            "timeAsHost": {"years": 0, "months": 2},
                        },
                        "about": {
                            "localizedStringWithTranslationPreference": "Host bio"
                        },
                    },
                    "rules": {
                        "groupItems": [
                            {
                                "title": "Standard house rules",
                                "items": [
                                    {
                                        "type": "HOUSE_RULES_PETS",
                                        "title": "No pets",
                                        "icon": "SYSTEM_NO_PETS",
                                    }
                                ],
                            },
                            {
                                "title": "Additional rules from the host",
                                "items": [
                                    {
                                        "type": "HOUSE_RULES_ADDITIONAL_RULES",
                                        "title": "During the stay",
                                        "description": {"text": "Please be quiet."},
                                    }
                                ],
                            },
                        ]
                    },
                    "highlights": [
                        {
                            "headline": {"localizedContent": "Near the beach"},
                            "body": {"localizedContent": "One minute away"},
                            "icon": {"imageContent": "https://example.com/icon.png"},
                        },
                        {
                            "headline": {
                                "ugcContent": {
                                    "localizedStringWithTranslationPreference": "Pool"
                                }
                            },
                            "body": {
                                "ugcContent": {
                                    "localizedStringWithTranslationPreference": "Shared pool"
                                }
                            },
                        },
                    ],
                    "location": {
                        "seeAllLocationDetails": [
                            {
                                "title": "Neighborhood",
                                "content": {"htmlText": "Close to everything."},
                            }
                        ]
                    },
                    "overview": {
                        "title": "Entire apartment",
                        "items": ["2 guests", {"text": "1 bedroom"}],
                    },
                },
            },
        }
    }


class RemainingNodeFieldTests(unittest.TestCase):
    def test_populates_fields_moved_under_data_node(self):
        data = standardize.from_details(node_meta())

        self.assertEqual(data["title"], "Modern apartment")
        self.assertEqual(
            data["host"],
            {
                "id": "123",
                "name": "Host Name",
                "joined_on": "2 months hosting",
                "description": "Host bio",
            },
        )
        self.assertEqual(data["co_hosts"], [{"id": "456", "name": "Alex"}])
        self.assertEqual(
            data["house_rules"]["general"],
            [
                {
                    "title": "Standard house rules",
                    "values": [{"title": "No pets", "icon": "SYSTEM_NO_PETS"}],
                },
                {
                    "title": "Additional rules from the host",
                    "values": [{"title": "During the stay", "icon": ""}],
                },
            ],
        )
        self.assertEqual(
            data["house_rules"]["aditional"],
            "During the stay: Please be quiet.",
        )
        self.assertEqual(
            data["highlights"],
            [
                {
                    "title": "Near the beach",
                    "subtitle": "One minute away",
                    "icon": "https://example.com/icon.png",
                },
                {"title": "Pool", "subtitle": "Shared pool", "icon": ""},
            ],
        )
        self.assertEqual(
            data["location_descriptions"],
            [{"title": "Neighborhood", "content": "Close to everything."}],
        )
        self.assertEqual(
            data["sub_description"],
            {"title": "Entire apartment", "items": ["2 guests", "1 bedroom"]},
        )
        self.assertIs(data["is_guest_favorite"], True)

    def test_legacy_title_wins_over_node_fallback(self):
        meta = node_meta()
        meta["data"]["presentation"]["stayProductDetailPage"]["sections"]["sections"] = [
            {"title": "Legacy title", "section": {"__typename": "PdpTitleSection"}}
        ]

        data = standardize.from_details(meta)

        self.assertEqual(data["title"], "Legacy title")

    def test_missing_node_fields_do_not_crash(self):
        meta = node_meta()
        meta["data"]["node"] = {
            "pdpPresentation": {
                "hostInfo": None,
                "rules": None,
                "highlights": None,
                "location": None,
                "overview": None,
                "title": None,
            }
        }

        data = standardize.from_details(meta)

        self.assertEqual(data["host"]["id"], "")
        self.assertEqual(data["co_hosts"], [])
        self.assertEqual(data["house_rules"]["general"], [])
        self.assertEqual(data["highlights"], [])
        self.assertEqual(data["location_descriptions"], [])
        self.assertEqual(data["sub_description"], {"title": "", "items": []})
        self.assertIs(data["is_guest_favorite"], False)


if __name__ == "__main__":
    unittest.main()

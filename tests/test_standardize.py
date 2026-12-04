import unittest

from pyairbnb import standardize


def details_meta(sections, amenities=None):
    meta = {
        "data": {
            "presentation": {
                "stayProductDetailPage": {
                    "sections": {
                        "metadata": {
                            "loggingContext": {
                                "eventDataLogging": {
                                    "listingLat": 1.0,
                                    "listingLng": 2.0,
                                    "roomType": "Entire home",
                                    "visibleReviewCount": 10,
                                }
                            },
                            "seoFeatures": {"title": "Sunny Flat - great location"},
                            "sharingConfig": {"title": "Sunny Flat in Barranco"},
                        },
                        "sections": sections,
                    }
                }
            }
        }
    }
    if amenities is not None:
        meta["data"]["node"] = {"pdpPresentation": {"amenities": amenities}}
    return meta


class FromDetailsFallbackTests(unittest.TestCase):
    def test_title_falls_back_to_seo_features_when_section_missing(self):
        data = standardize.from_details(details_meta([]))
        self.assertEqual(data["title"], "Sunny Flat")
        self.assertEqual(data["sub_description"]["title"], "Sunny Flat in Barranco")

    def test_primary_title_section_wins_over_fallback(self):
        meta = details_meta(
            [{"title": "Primary Title", "section": {"__typename": "PdpTitleSection"}}]
        )
        data = standardize.from_details(meta)
        self.assertEqual(data["title"], "Primary Title")

    def test_description_falls_back_to_description_modal(self):
        meta = details_meta(
            [
                {
                    "sectionId": "DESCRIPTION_MODAL",
                    "section": {
                        "items": [
                            {"title": "The space", "html": {"htmlText": "<p>Bright flat</p>"}},
                            {"html": {"htmlText": "No header text"}},
                        ]
                    },
                }
            ]
        )
        data = standardize.from_details(meta)
        self.assertEqual(
            data["description"],
            "The space: <p>Bright flat</p>\n\nNo header text",
        )

    def test_amenities_fall_back_to_preview_groups(self):
        meta = details_meta(
            [{"section": {"__typename": "AmenitiesSection"}}],
            amenities={
                "previewAmenitiesGroups": [
                    {
                        "title": "What this place offers",
                        "amenities": [
                            {
                                "title": "Wifi",
                                "subtitle": {"text": "Fast"},
                                "icon": "wifi",
                                "available": True,
                            }
                        ],
                    }
                ]
            },
        )
        data = standardize.from_details(meta)
        self.assertEqual(data["amenities"][0]["values"][0]["title"], "Wifi")
        self.assertEqual(data["amenities"][0]["values"][0]["available"], True)

    def test_amenities_see_all_groups_take_priority_over_preview(self):
        meta = details_meta(
            [{"section": {"__typename": "AmenitiesSection"}}],
            amenities={
                "seeAllAmenitiesGroups": [
                    {
                        "title": "What this place offers",
                        "amenities": [{"title": "Pool", "available": True}],
                    }
                ],
                "previewAmenitiesGroups": [
                    {
                        "title": "What this place offers",
                        "amenities": [{"title": "Wifi", "available": True}],
                    }
                ],
            },
        )
        data = standardize.from_details(meta)
        self.assertEqual(data["amenities"][0]["values"][0]["title"], "Pool")

    def test_not_included_amenity_group_marks_unavailable(self):
        for group_title in ("Not included", "What this place doesn't include"):
            with self.subTest(group_title=group_title):
                meta = details_meta(
                    [{"section": {"__typename": "AmenitiesSection"}}],
                    amenities={
                        "seeAllAmenitiesGroups": [
                            {
                                "title": group_title,
                                "amenities": [{"title": "Dryer", "icon": "dryer"}],
                            }
                        ]
                    },
                )
                data = standardize.from_details(meta)
                self.assertEqual(data["amenities"][0]["values"][0]["available"], False)


# Current live pages still send an empty PhotoTourModalSection; the photos live in node.pdpPresentation.mediaTour.
EMPTY_PHOTO_TOUR_SECTION = {"section": {"__typename": "PhotoTourModalSection"}}


def node_layout_meta(space_type="ENTIRE_HOME", sections=None):
    """Current room page shape: no metadata.loggingContext, facts under data.node."""
    return {
        "data": {
            "presentation": {
                "stayProductDetailPage": {
                    "sections": {
                        "metadata": {"__typename": "PdpMetadata", "errorData": None},
                        "sections": [EMPTY_PHOTO_TOUR_SECTION] if sections is None else sections,
                    }
                }
            },
            "node": {
                "spaceType": space_type,
                "personCapacity": 3,
                "location": {"coordinate": {"latitude": 13.75411, "longitude": 100.58297}},
                "listingRatingStats": {
                    "overallRatingStats": {"ratingCount": "1625", "ratingAverage": 4.92},
                    "categoryRatingStats": [
                        {"categoryTypeA": "CHECKIN", "value": {"ratingAverage": 4.95}},
                        {"categoryTypeA": "ACCURACY", "value": {"ratingAverage": 4.93}},
                        {"categoryTypeA": "LOCATION", "value": {"ratingAverage": 4.76}},
                        {"categoryTypeA": "COMMUNICATION", "value": {"ratingAverage": 4.96}},
                        {"categoryTypeA": "VALUE", "value": {"ratingAverage": 4.91}},
                        {"categoryTypeA": "CLEANLINESS", "value": {"ratingAverage": 4.88}},
                    ],
                },
                "pdpPresentation": {
                    "hostInfo": {"passportData": {"isSuperhost": True}},
                    "mediaTour": {
                        "stops": [
                            {
                                "name": "Living room",
                                "items": [
                                    {"image": {"uri": "https://a0.muscache.com/living-1.jpeg"}},
                                    {"image": {"uri": "https://a0.muscache.com/living-2.jpeg"}},
                                ],
                            },
                            {
                                "name": "Pool",
                                "items": [{"image": {"uri": "https://a0.muscache.com/pool-1.jpeg"}}],
                            },
                        ]
                    },
                },
            },
        }
    }


class FromDetailsNodeLayoutTests(unittest.TestCase):
    def test_reads_fields_and_images_from_node_layout(self):
        data = standardize.from_details(node_layout_meta())
        self.assertEqual(data["coordinates"], {"latitude": 13.75411, "longitude": 100.58297})
        self.assertIs(data["is_super_host"], True)
        self.assertEqual(data["person_capacity"], 3)
        self.assertEqual(
            data["rating"],
            {
                "accuracy": 4.93,
                "checking": 4.95,
                "cleanliness": 4.88,
                "communication": 4.96,
                "location": 4.76,
                "value": 4.91,
                "guest_satisfaction": 4.92,
                "review_count": 1625,
            },
        )
        self.assertEqual(
            data["images"],
            [
                {"title": "Living room image 1", "url": "https://a0.muscache.com/living-1.jpeg"},
                {"title": "Living room image 2", "url": "https://a0.muscache.com/living-2.jpeg"},
                {"title": "Pool image 1", "url": "https://a0.muscache.com/pool-1.jpeg"},
            ],
        )

    def test_maps_space_type_to_legacy_room_type_wording(self):
        cases = {
            "ENTIRE_HOME": "Entire home/apt",
            "PRIVATE_ROOM": "Private room",
            "SHARED_ROOM": "Shared room",
            "HOTEL_ROOM": "Hotel room",
            "SOMETHING_NEW": "SOMETHING_NEW",
        }
        for space_type, room_type in cases.items():
            with self.subTest(space_type=space_type):
                data = standardize.from_details(node_layout_meta(space_type=space_type))
                self.assertEqual(data["room_type"], room_type)

    def test_photo_tour_precedence_and_empty_url_fallback(self):
        def photo_section(base_url):
            return [
                {
                    "section": {
                        "__typename": "PhotoTourModalSection",
                        "mediaItems": [{"accessibilityLabel": "Kitchen image 1", "baseUrl": base_url}],
                    }
                }
            ]

        kept = standardize.from_details(node_layout_meta(sections=photo_section("https://a0.muscache.com/k.jpeg")))
        self.assertEqual(kept["images"], [{"title": "Kitchen image 1", "url": "https://a0.muscache.com/k.jpeg"}])

        fallback = standardize.from_details(node_layout_meta(sections=photo_section(None)))
        self.assertEqual(
            fallback["images"][0],
            {"title": "Living room image 1", "url": "https://a0.muscache.com/living-1.jpeg"},
        )
        self.assertEqual(len(fallback["images"]), 3)

    def test_media_tour_skips_bad_entries_and_formats_unnamed_stops(self):
        meta = node_layout_meta()
        meta["data"]["node"]["pdpPresentation"]["mediaTour"]["stops"] = [
            None,
            {
                "name": "Kitchen",
                "items": [
                    None,
                    {"image": {"uri": ""}},
                    {"image": None},
                    {"image": {"uri": "https://a0.muscache.com/k-1.jpeg"}},
                    {"image": {"uri": "https://a0.muscache.com/k-2.jpeg"}},
                ],
            },
            {"name": None, "items": [{"image": {"uri": "https://a0.muscache.com/u-1.jpeg"}}]},
            {"name": "", "items": [{"image": {"uri": "https://a0.muscache.com/u-2.jpeg"}}]},
            {"name": "  ", "items": [{"image": {"uri": "https://a0.muscache.com/u-3.jpeg"}}]},
        ]
        data = standardize.from_details(meta)
        self.assertEqual(
            data["images"],
            [
                {"title": "Kitchen image 1", "url": "https://a0.muscache.com/k-1.jpeg"},
                {"title": "Kitchen image 2", "url": "https://a0.muscache.com/k-2.jpeg"},
                {"title": "Image 1", "url": "https://a0.muscache.com/u-1.jpeg"},
                {"title": "Image 1", "url": "https://a0.muscache.com/u-2.jpeg"},
                {"title": "Image 1", "url": "https://a0.muscache.com/u-3.jpeg"},
            ],
        )

    def test_missing_and_malformed_node_values_fall_back_to_defaults(self):
        missing = node_layout_meta()
        del missing["data"]["node"]
        data = standardize.from_details(missing)
        self.assertEqual(data["coordinates"], {"latitude": 0, "longitude": 0})
        self.assertEqual(data["images"], [])

        partial = node_layout_meta()
        partial["data"]["node"] = {
            "spaceType": None,
            "location": {"coordinate": {"latitude": None, "longitude": None}},
            "listingRatingStats": None,
            "pdpPresentation": {"hostInfo": None, "mediaTour": None},
        }
        data = standardize.from_details(partial)
        self.assertEqual(data["coordinates"], {"latitude": 0, "longitude": 0})
        self.assertEqual(data["room_type"], "")
        self.assertEqual(data["is_super_host"], "")
        self.assertEqual(data["person_capacity"], 0)
        self.assertEqual(data["rating"]["guest_satisfaction"], 0)
        self.assertEqual(data["rating"]["review_count"], 0)
        self.assertEqual(data["images"], [])

        for rating_count in ("", "N/A"):
            with self.subTest(rating_count=rating_count):
                edge = node_layout_meta()
                node = edge["data"]["node"]
                node["pdpPresentation"]["hostInfo"]["passportData"]["isSuperhost"] = False
                node["listingRatingStats"]["overallRatingStats"]["ratingCount"] = rating_count
                node["listingRatingStats"]["categoryRatingStats"].extend([
                    None,
                    {"categoryTypeA": None, "value": {"ratingAverage": 1.0}},
                    {"categoryTypeA": "OVERALL", "value": {"ratingAverage": 1.0}},
                    {"categoryTypeA": 42, "value": {"ratingAverage": 1.0}},
                ])
                data = standardize.from_details(edge)
                self.assertIs(data["is_super_host"], False)
                self.assertEqual(data["rating"]["accuracy"], 4.93)
                self.assertEqual(data["rating"]["review_count"], 0)
                self.assertNotIn("overall", data["rating"])

    def test_event_data_logging_wins_when_present(self):
        meta = details_meta([])
        meta["data"]["node"] = node_layout_meta()["data"]["node"]
        data = standardize.from_details(meta)
        self.assertEqual(data["coordinates"], {"latitude": 1.0, "longitude": 2.0})
        self.assertEqual(data["room_type"], "Entire home")
        self.assertEqual(data["rating"]["review_count"], 10)
        # The old block alone no longer brings photos; they still come from the media tour.
        self.assertEqual(len(data["images"]), 3)


if __name__ == "__main__":
    unittest.main()

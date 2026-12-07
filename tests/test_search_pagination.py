import base64
import json
import unittest
from unittest.mock import patch

import pyairbnb


def cursor(items_offset, sg):
    """A StaysSearch cursor as Airbnb sends it since Dec 2026: offsets plus an "sg" list that changes per answer."""
    position = {"section_offset": 0, "items_offset": items_offset, "version": 1, "sg": sg}
    return base64.b64encode(json.dumps(position).encode()).decode()


def page(results, **pagination):
    """A fake StaysSearch response; `standardize.from_search` is patched to read `results` off it."""
    return {"results": results, "data": {"presentation": {"staysSearch": {"results": {"paginationInfo": pagination}}}}}


@patch("pyairbnb.start.standardize.from_search", side_effect=lambda raw: raw["results"])
@patch("pyairbnb.start.api.get", return_value="key")
class SearchPaginationTests(unittest.TestCase):
    def run_both(self, pages):
        """Runs search_all and search_all_from_url over the same pages; returns (results, cursors asked for) of each."""
        out = []
        for call in (
            lambda: pyairbnb.search_all("", "", 1, 1, 0, 0, 10, 0, 0),
            lambda: pyairbnb.search_all_from_url("https://www.airbnb.com/s/x/homes?ne_lat=1"),
        ):
            with patch("pyairbnb.start.search.get", side_effect=list(pages)) as get:
                results = call()
            out.append((results, [c.kwargs.get("cursor", c.args[1] if len(c.args) > 1 else None) for c in get.call_args_list]))
        return out

    def test_follows_next_page_cursor(self, *_):
        pages = [page([1, 2], nextPageCursor="b"), page([3], nextPageCursor=None)]
        for results, cursors in self.run_both(pages):
            self.assertEqual(results, [1, 2, 3])
            self.assertEqual(cursors, ["", "b"])

    def test_follows_page_cursors_listed_up_front(self, *_):
        cursors_up_front = {"pageCursors": ["a", "b", "c"]}
        pages = [page([1], **cursors_up_front), page([2], **cursors_up_front), page([3], **cursors_up_front)]
        for results, cursors in self.run_both(pages):
            self.assertEqual(results, [1, 2, 3])
            self.assertEqual(cursors, ["", "b", "c"])

    def test_single_page_makes_one_request(self, *_):
        for results, cursors in self.run_both([page([1], pageCursors=["a"])]):
            self.assertEqual(results, [1])
            self.assertEqual(cursors, [""])

    def test_a_repeated_cursor_does_not_loop(self, *_):
        pages = [page([1], nextPageCursor="b"), page([2], nextPageCursor="b")]
        for results, cursors in self.run_both(pages):
            self.assertEqual(results, [1, 2])
            self.assertEqual(cursors, ["", "b"])

    def test_renamed_cursors_do_not_loop(self, *_):
        # Every answer lists the same three pages under new cursors; a page is known by its offset.
        pages = [page([n], pageCursors=[cursor(o, list(range(n))) for o in (0, 40, 80)]) for n in range(1, 4)]
        for results, cursors in self.run_both(pages):
            self.assertEqual(results, [1, 2, 3])
            self.assertEqual(cursors, ["", cursor(40, [0]), cursor(80, [0, 1])])

    def test_stops_at_the_page_limit(self, *_):
        # A cursor change nobody foresaw must not turn into an endless search.
        pages = [page([n], nextPageCursor=f"next-{n}") for n in range(1, 20)]
        for results, cursors in self.run_both(pages):
            self.assertEqual(results, list(range(1, 8)))
            self.assertEqual(len(cursors), 7)

    def test_empty_page_stops(self, *_):
        for results, cursors in self.run_both([page([], pageCursors=["a", "b"])]):
            self.assertEqual(results, [])
            self.assertEqual(cursors, [""])

    def test_duplicate_listings_across_pages_are_returned_once(self, *_):
        pages = [
            page([{"room_id": "1"}, {"room_id": "2"}], nextPageCursor="b"),
            page([{"room_id": "2"}, {"room_id": "3"}], nextPageCursor=None),
        ]
        for results, cursors in self.run_both(pages):
            self.assertEqual(
                results,
                [{"room_id": "1"}, {"room_id": "2"}, {"room_id": "3"}],
            )
            self.assertEqual(cursors, ["", "b"])


if __name__ == "__main__":
    unittest.main()

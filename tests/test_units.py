import os
import tempfile
import unittest

from lolrunes.cdragon import StaticData, champion_id
from lolrunes.console import champion_thumbnail
from lolrunes.lcu import bindable_pages, current_editable_page, fill_profile_pages, is_editable_page, is_max_pages_response, pick_page, pick_pages, prioritized_profile_pages, recommendation_positions, reusable_page, unique_keystone_pages
from lolrunes.modes import lcu_position, map_id, role
from lolrunes.profile_cache import load_profiles, profile_dir, save_profiles
from lolrunes.rune_page import RunePage, name_pages_by_keystone, normalize_page, short_keystone_name
from lolrunes.tray import create_icon_image
from lolrunes.watcher import find_local_member, local_pick_locked


class UnitTests(unittest.TestCase):
    def test_champion_lookup_ignores_spacing_and_case(self):
        data = StaticData(champions=[{"id": 64, "name": "Lee Sin"}], perks=[], styles=[])
        self.assertEqual(champion_id(data, "leesin"), 64)

    def test_mode_and_role_aliases(self):
        self.assertEqual(map_id("aram"), 12)
        self.assertEqual(role("adc"), "BOTTOM")
        self.assertEqual(lcu_position(""), "NONE")
        self.assertEqual(lcu_position(None), "NONE")

    def test_pick_page_accepts_wrapped_response(self):
        raw = {"recommendedPages": [{"primaryStyleId": 8000, "subStyleId": 8100, "selectedPerkIds": [1]}]}
        self.assertEqual(pick_page(raw), raw["recommendedPages"][0])
        self.assertEqual(pick_pages(raw), raw["recommendedPages"])

    def test_normalize_page_accepts_lcu_shape(self):
        page = normalize_page(
            {
                "name": "Test",
                "primaryStyleId": 8000,
                "subStyleId": 8100,
                "selectedPerkIds": [8005, 9111, 9104, 8014, 8126, 8135, 5005, 5008, 5011],
            },
            "Fallback",
        )
        self.assertEqual(page.name, "Test")
        self.assertEqual(page.primary_style_id, 8000)
        self.assertIn(8126, page.selected_perk_ids)

    def test_normalize_page_accepts_recommended_page_shape(self):
        page = normalize_page(
            {
                "primaryPerkStyleId": 8000,
                "secondaryPerkStyleId": 8100,
                "perks": [
                    {"id": 8010},
                    {"id": 9111},
                    {"id": 9105},
                    {"id": 8299},
                    {"id": 8143},
                    {"id": 8138},
                    {"id": 5008},
                    {"id": 5008},
                    {"id": 5011},
                ],
            },
            "Fallback",
        )
        self.assertEqual(page.primary_style_id, 8000)
        self.assertEqual(page.sub_style_id, 8100)
        self.assertEqual(page.selected_perk_ids[0], 8010)

    def test_champ_select_helpers_find_local_locked_pick(self):
        session = {
            "localPlayerCellId": 3,
            "myTeam": [{"cellId": 3, "championId": 103, "assignedPosition": "MIDDLE"}],
            "theirTeam": [],
            "actions": [
                [{"actorCellId": 3, "type": "pick", "completed": True}],
                [{"actorCellId": 4, "type": "pick", "completed": False}],
            ],
        }
        self.assertEqual(find_local_member(session, 3)["championId"], 103)
        self.assertTrue(local_pick_locked(session, 3))

    def test_max_pages_helpers(self):
        self.assertTrue(is_max_pages_response({"message": "Max pages reached"}))
        pages = [
            {"id": 1, "name": "Manual", "isDeletable": True, "lastModified": 20},
            {"id": 2, "name": "Auto Zed", "isDeletable": True, "lastModified": 10},
        ]
        self.assertEqual(reusable_page(pages)["id"], 2)

    def test_current_editable_page(self):
        pages = [
            {"id": 1, "name": "Default", "current": True, "isDeletable": False},
            {"id": 2, "name": "Manual", "current": False, "isDeletable": True},
        ]
        self.assertIsNone(current_editable_page(pages))
        pages[1]["current"] = True
        self.assertEqual(current_editable_page(pages)["id"], 2)
        self.assertFalse(is_editable_page({"isEditable": False}))

    def test_unique_keystone_pages(self):
        pages = [
            RunePage("Electrocute 1", 8100, 8000, [8112, 1, 2, 3, 4, 5]),
            RunePage("Electrocute 2", 8100, 8200, [8112, 6, 7, 8, 9, 10]),
            RunePage("Conqueror", 8000, 8100, [8010, 1, 2, 3, 4, 5]),
        ]
        unique = unique_keystone_pages(pages)
        self.assertEqual([page.name for page in unique], ["Electrocute 1", "Conqueror"])

    def test_prioritized_profile_pages_fills_with_secondary_variants(self):
        pages = [
            RunePage("DH Sorcery", 8100, 8200, [8128, 1, 2, 3, 4, 5]),
            RunePage("DH Precision", 8100, 8000, [8128, 6, 7, 8, 9, 10]),
            RunePage("DH Resolve", 8100, 8400, [8128, 11, 12, 13, 14, 15]),
            RunePage("Electrocute Sorcery", 8100, 8200, [8112, 1, 2, 3, 4, 5]),
            RunePage("Electrocute Precision", 8100, 8000, [8112, 6, 7, 8, 9, 10]),
            RunePage("Conqueror Domination", 8000, 8100, [8010, 1, 2, 3, 4, 5]),
            RunePage("Conqueror Resolve", 8000, 8400, [8010, 6, 7, 8, 9, 10]),
            RunePage("DH Inspiration", 8100, 8300, [8128, 16, 17, 18, 19, 20]),
        ]
        selected = prioritized_profile_pages(pages, 7)
        self.assertEqual(
            [page.name for page in selected],
            [
                "DH Sorcery",
                "DH Precision",
                "DH Resolve",
                "Electrocute Sorcery",
                "Electrocute Precision",
                "Conqueror Domination",
                "Conqueror Resolve",
            ],
        )

    def test_fill_profile_pages_repeats_when_lcu_has_too_few_profiles(self):
        pages = [
            RunePage("DH", 8100, 8200, [8128, 1, 2, 3, 4, 5]),
            RunePage("Electrocute", 8100, 8000, [8112, 6, 7, 8, 9, 10]),
            RunePage("Conqueror", 8000, 8100, [8010, 11, 12, 13, 14, 15]),
        ]
        selected = fill_profile_pages(pages, 7)
        self.assertEqual(len(selected), 7)
        self.assertEqual([page.name for page in selected], ["DH", "Electrocute", "Conqueror", "DH", "Electrocute", "Conqueror", "DH"])

    def test_recommendation_positions_try_selected_role_first_then_fallback_roles(self):
        self.assertEqual(
            recommendation_positions("JUNGLE"),
            ["JUNGLE", "MIDDLE", "TOP", "BOTTOM", "UTILITY", "NONE"],
        )

    def test_name_pages_by_keystone(self):
        pages = [
            RunePage("Old", 8100, 8000, [8128, 1, 2, 3, 4, 5]),
            RunePage("Old", 8100, 8000, [8112, 1, 2, 3, 4, 5]),
        ]
        named = name_pages_by_keystone("Zed", pages, {8128: "Dark Harvest", 8112: "Electrocute"})
        self.assertEqual([page.name for page in named], ["Zed-Dark Harvest", "Zed-Electrocute"])

    def test_name_pages_by_keystone_uses_two_word_label_and_unique_suffix(self):
        pages = [
            RunePage("Old", 8100, 8000, [8128, 1, 2, 3, 4, 5]),
            RunePage("Old", 8100, 8000, [8128, 6, 7, 8, 9, 10]),
        ]
        named = name_pages_by_keystone("Zed", pages, {8128: "Thu thập hắc ám"})
        self.assertEqual([page.name for page in named], ["Zed-Thu thập", "Zed-Thu thập #2"])
        self.assertEqual(short_keystone_name("Quyền năng bất diệt"), "Quyền năng")

    def test_bindable_pages_prefers_current_champion_pages(self):
        pages = [
            {"id": 1, "name": "Manual", "isDeletable": True, "lastModified": 10},
            {"id": 2, "name": "Zed-Electrocute", "isDeletable": True, "lastModified": 30},
            {"id": 3, "name": "[Ahri] Electrocute", "isDeletable": True, "lastModified": 1},
            {"id": 4, "name": "Default", "isDeletable": False, "lastModified": 0},
        ]
        self.assertEqual([page["id"] for page in bindable_pages(pages, "Zed")], [2, 3, 1])

    def test_champion_thumbnail_contains_name(self):
        self.assertIn("ZED", champion_thumbnail("Zed"))

    def test_tray_icon_image(self):
        image = create_icon_image()
        self.assertEqual(image.size, (64, 64))

    def test_profile_cache_round_trip(self):
        old_cache = os.environ.get("LOLRUNES_CACHE_DIR")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["LOLRUNES_CACHE_DIR"] = tmp
                pages = [
                    RunePage("Auto Zed #1", 8100, 8200, [8112, 1, 2, 3, 4, 5]),
                    RunePage("Auto Zed #2", 8000, 8100, [8010, 1, 2, 3, 4, 5]),
                ]
                save_profiles(238, "NONE", 12, pages)
                directory = profile_dir(238, "NONE", 12)
                self.assertTrue((directory / "01.json").exists())
                self.assertTrue((directory / "02.json").exists())
                loaded = load_profiles(238, "NONE", 12, "Auto Zed")
                self.assertEqual([page.selected_perk_ids[0] for page in loaded], [8112, 8010])
                self.assertEqual(loaded[1].name, "Auto Zed #2")
        finally:
            if old_cache is None:
                os.environ.pop("LOLRUNES_CACHE_DIR", None)
            else:
                os.environ["LOLRUNES_CACHE_DIR"] = old_cache


if __name__ == "__main__":
    unittest.main()

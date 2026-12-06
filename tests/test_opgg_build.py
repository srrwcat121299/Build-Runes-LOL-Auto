import unittest

from lolrunes.opgg_build import parse_build


class OpggBuildTests(unittest.TestCase):
    def test_stats_follow_the_table_meaning_and_depth_is_win_rate_only(self):
        icon = '<img src="https://opgg-static.akamaized.net/meta/item/1055.png" alt="Doran&#x27;s Blade">'
        html = (
            '<table><caption>Items Table</caption><tbody><tr><td>' + icon +
            '</td><td>44.64% <span>1,000 games</span></td><td>49.59%</td></tr></tbody></table>'
            '<table><caption>Depth <!-- -->4<!-- --> Items Table</caption><tbody><tr><td>' + icon +
            '</td><td>59.10% <span>10 games</span></td></tr></tbody></table>'
            '<table><caption>SkillOrder Table</caption><tbody><tr><td>'
            '<strong translate="no">Q</strong><strong translate="no">W</strong><strong translate="no">E</strong>'
            '</td><td>37.87%</td><td>54.59%</td></tr></tbody></table>'
        )
        result = parse_build(html)
        starter = result['starter'][0]
        self.assertEqual(starter['icons'][0]['name'], "Doran's Blade")
        self.assertEqual((starter['pick'], starter['win']), ('44.64%', '49.59%'))
        self.assertEqual(result['fourth'][0]['win'], '59.10%')
        self.assertNotIn('pick', result['fourth'][0])
        self.assertEqual(result['skills'][0]['order'], ['Q', 'W', 'E'])
        self.assertNotIn('fifth', result)

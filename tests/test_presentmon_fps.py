import unittest

from lolrunes.presentmon_fps import FrameStats, GameTracker, parse_rows


# Header as printed by Intel PresentMon 2.6.0 (trimmed).
HEADER = ("Application,ProcessID,SwapChainAddress,PresentRuntime,SyncInterval,PresentFlags,AllowsTearing,PresentMode,"
          "TimeInMs,MsBetweenSimulationStart,MsBetweenPresents,MsBetweenDisplayChange,MsBetweenAppStart")


class PresentMonTests(unittest.TestCase):
    def test_prefers_raw_present_to_present_column(self):
        frames = []
        lines = [HEADER, "League of Legends.exe,42,0x1,DXGI,0,0,1,Hardware: Independent Flip,10.5,NA,6.25,6.3,6.1",
                 "", "broken", "League of Legends.exe,42,0x1,DXGI,0,0,1,Composed: Flip,11.0,NA,NA,NA,NA"]
        parse_rows(lines, lambda app, pid, ms: frames.append((app, pid, ms)))
        # The NA row still counts as activity for game detection, without a frametime.
        self.assertEqual(frames, [("League of Legends.exe", 42, 6.25), ("League of Legends.exe", 42, None)])

    def test_falls_back_when_v1_column_is_missing(self):
        frames = []
        parse_rows(["Application,ProcessID,CPUStartTime,FrameTime", "a.exe,7,0.1,16.6"],
                   lambda app, pid, ms: frames.append((app, pid, ms)))
        self.assertEqual(frames, [("a.exe", 7, 16.6)])

    @staticmethod
    def feed(tracker, app, pid, start, seconds, fps=60):
        for i in range(int(seconds * fps)):
            tracker.frame(app, pid, start + i / fps)

    def test_tracker_picks_the_rendering_foreground_game(self):
        tracker = GameTracker()
        self.feed(tracker, "cs2.exe", 10, 0, 2)
        self.feed(tracker, "chrome.exe", 20, 0, 2)
        self.assertTrue(tracker.choose(10, "Counter-Strike 2", 2.0))
        self.assertEqual((tracker.target, tracker.title), (10, "Counter-Strike 2"))
        self.assertTrue(tracker.frame("cs2.exe", 10, 2.01))
        self.assertFalse(tracker.frame("chrome.exe", 20, 2.01))

    def test_tracker_ignores_non_games_and_keeps_the_game_on_alt_tab(self):
        tracker = GameTracker()
        self.feed(tracker, "chrome.exe", 20, 0, 2)
        self.assertFalse(tracker.choose(20, "YouTube", 2.0))
        self.assertIsNone(tracker.target)
        self.feed(tracker, "Game.exe", 10, 2, 2)
        tracker.choose(10, "", 4.0)
        self.assertEqual(tracker.title, "Game")  # falls back to the exe name
        self.feed(tracker, "Game.exe", 10, 4, 1)
        self.assertFalse(tracker.choose(20, "YouTube", 5.0))  # alt-tab to the browser
        self.assertEqual(tracker.target, 10)

    def test_tracker_needs_a_real_frame_rate_and_drops_closed_games(self):
        tracker = GameTracker()
        for t in (0, 0.5):
            tracker.frame("notepad.exe", 30, t)  # 2 fps: not a game
        self.assertFalse(tracker.choose(30, "Notepad", 0.6))
        self.feed(tracker, "Game.exe", 10, 0, 1)
        tracker.choose(10, "Game", 1.0)
        self.assertTrue(tracker.choose(0, "", 1.0 + 3))  # no frames for > 2.5 s
        self.assertIsNone(tracker.target)

    def test_tracker_respects_custom_exclusions(self):
        tracker = GameTracker(frozenset({"launcher.exe"}))
        self.feed(tracker, "Launcher.exe", 5, 0, 1)
        self.assertFalse(tracker.choose(5, "Launcher", 1.0))

    def test_rtss_style_stats(self):
        stats = FrameStats()
        for _ in range(1998):
            stats.add(42, 5.0)       # nine 1000 ms intervals at 200 fps
        stats.add(42, 50.0)          # closes a 1040 ms interval: 199 frames -> 191.3 fps
        stats.add(42, 50.0)
        stats.close_slice()
        sample = stats.snapshot()
        self.assertEqual(sample["average"], round(2000 * 1000 / (1998 * 5 + 100), 1))
        self.assertEqual(sample["realtime"], 191.3)  # last completed averaging interval
        self.assertEqual(sample["minimum"], 191.3)
        self.assertEqual(sample["maximum"], 200.0)
        self.assertEqual(sample["frametime"], 50.0)  # last frame
        self.assertAlmostEqual(sample["low01"], 20.0, delta=0.1)
        self.assertEqual(sample["history"], [50.0])  # slowest frame of the slice

    def test_low01_is_a_percentile_not_an_average(self):
        stats = FrameStats()
        for _ in range(1998):
            stats.add(1, 5.0)
        stats.add(1, 40.0)
        stats.add(1, 100.0)
        # 2 frames = 0.1% of 2000; the threshold is the 2nd-slowest frame (40 ms), not mean(40, 100).
        self.assertAlmostEqual(stats.snapshot()["low01"], 25.0, delta=0.1)

    def test_framerate_waits_for_a_full_interval(self):
        stats = FrameStats()
        for _ in range(100):
            stats.add(1, 5.0)
        sample = stats.snapshot()
        self.assertEqual(sample["average"], 200.0)
        self.assertNotIn("realtime", sample)
        self.assertNotIn("low01", sample)

    def test_new_process_resets(self):
        stats = FrameStats()
        stats.add(1, 10.0)
        stats.add(2, 5.0)
        self.assertEqual(stats.snapshot()["average"], 200.0)
        self.assertEqual(FrameStats().snapshot(), {})


if __name__ == "__main__":
    unittest.main()

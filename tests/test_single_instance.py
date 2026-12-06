import sys
import unittest
import uuid

from lolrunes import single_instance


@unittest.skipUnless(sys.platform == "win32", "named mutexes are Windows only")
class SingleInstanceTests(unittest.TestCase):
    def test_the_second_copy_is_refused(self):
        name = "Local\LOLRunesAuto.Test." + uuid.uuid4().hex
        self.assertTrue(single_instance.acquire(name))
        self.assertFalse(single_instance.acquire(name))


if __name__ == "__main__":
    unittest.main()

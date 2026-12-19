from concurrent.futures import ThreadPoolExecutor
import unittest
import test_manufacturing as fixture
from app.manufacturing.store import connection


class StoreStartupTests(unittest.TestCase):
    setUp = fixture.ManufacturingTests.setUp
    tearDown = fixture.ManufacturingTests.tearDown

    def test_concurrent_first_reads_initialize_one_fresh_database(self):
        paths=['/m/overview','/m/units','/m/issues','/m/audit','/m/overview']
        with ThreadPoolExecutor(max_workers=5) as pool:
            replies=list(pool.map(self.client.get,paths))
        self.assertEqual([reply.status_code for reply in replies],[200]*5)
        with connection() as db:
            self.assertEqual(db.execute('PRAGMA journal_mode').fetchone()[0],'wal')
            self.assertEqual(db.execute('PRAGMA foreign_keys').fetchone()[0],1)
            self.assertIsNotNone(db.execute("SELECT name FROM sqlite_master WHERE name='assembly_links'").fetchone())

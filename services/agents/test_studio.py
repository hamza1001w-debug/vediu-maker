import tempfile
import unittest
from pathlib import Path
from server import Studio


class StorageTests(unittest.TestCase):
    def test_database_backup_can_be_opened_independently(self):
        with tempfile.TemporaryDirectory() as temp:
            store=Studio(Path(temp)/'studio.sqlite3')
            with store.db() as db:store.save(db,{'id':'paid-assets','status':'review'},'saved')
            backup=store.backup()
            self.assertEqual(Studio(backup).all()[0]['id'],'paid-assets')
    def test_persistence_and_updates_survive_reopening(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'studio.sqlite3'
            store=Studio(path)
            with store.db() as db:store.save(db,{'id':'test','status':'queued'},'queued')
            with store.db() as db:store.save(db,{'id':'test','status':'review'},'rendered')
            self.assertEqual(Studio(path).all()[0]['status'],'review')
            with store.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM events').fetchone()[0],2)
    def test_failed_transaction_does_not_persist_partial_state(self):
        with tempfile.TemporaryDirectory() as temp:
            store=Studio(Path(temp)/'studio.sqlite3')
            with self.assertRaises(RuntimeError):
                with store.db() as db:
                    store.save(db,{'id':'test','status':'queued'},'queued')
                    raise RuntimeError('Interrupted transaction')
            self.assertEqual(store.all(),[])


if __name__=='__main__':unittest.main()

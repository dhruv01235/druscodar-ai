import os,sys,tempfile,unittest
os.environ.setdefault("DHRUVCODER_DB",os.path.join(tempfile.mkdtemp(),"h.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES",tempfile.mkdtemp())
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from dhruvcoder import terminal,workspace
class TestHumanFixes(unittest.TestCase):
    def test_cat_absolute_blocked(self): self.assertEqual(terminal.classify("cat /etc/passwd"),"blocked")
    def test_cat_traversal_blocked(self): self.assertEqual(terminal.classify("cat ../app.db"),"blocked")
    def test_shell_rm_blocked(self): self.assertEqual(terminal.classify("ls; rm x"),"blocked")
    def test_git_dir_blocked(self):
        with self.assertRaises(ValueError): workspace.write_file(9001,".git/config","evil")
    def test_missing_file_clean(self):
        with self.assertRaises(FileNotFoundError): workspace.read_file(9002,"nope.py")
    def test_bad_rollback(self):
        workspace.write_file(9003,"a.txt","x")
        with self.assertRaises(ValueError): workspace.rollback(9003,"zzzzzzz")
    def test_checkpoint_nonempty(self):
        workspace.write_file(9004,"a.txt","x"); self.assertGreaterEqual(len(workspace.checkpoint(9004,"t")),7)
    def test_delete_file(self):
        workspace.write_file(9005,"d.txt","x"); workspace.delete_file(9005,"d.txt")
        with self.assertRaises(FileNotFoundError): workspace.read_file(9005,"d.txt")
if __name__=="__main__": unittest.main()

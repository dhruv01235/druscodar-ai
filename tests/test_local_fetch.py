import os,unittest
JS=open(os.path.join(os.path.dirname(__file__),"..","static","app.js")).read()
HTML=open(os.path.join(os.path.dirname(__file__),"..","static","index.html")).read()
class LocalFetch(unittest.TestCase):
    def test_both_hosts_and_paths(self):
        for x in ["http://127.0.0.1:11434","http://localhost:11434","/api/tags","/v1/models"]:
            self.assertIn(x,JS)
    def test_pna(self): self.assertIn("targetAddressSpace:'local'",JS)
    def test_help_steps(self):
        for x in ["OLLAMA_ORIGINS","setx",'Quit Ollama',"Local network","127.0.0.1:8765","recommended"]:
            self.assertIn(x,JS+HTML)
    def test_blocked_message(self): self.assertIn("Private Network Access",JS)
if __name__=="__main__": unittest.main()

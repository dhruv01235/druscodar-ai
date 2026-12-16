import pathlib, time, unittest
from unittest import mock
ROOT=pathlib.Path(__file__).resolve().parent.parent
class AgentButton(unittest.TestCase):
    def test_no_prompt_shadow(self):
        html=(ROOT/'static/index.html').read_text(); js=(ROOT/'static/app.js').read_text()
        self.assertIn('id="taskprompt"',html); self.assertNotIn('id="prompt"',html)
        self.assertIn('id="runagentbtn"',html); self.assertIn("btn.disabled=true",js)
        self.assertIn("clearInterval(timer)",js)
    def test_demo_fast_and_fallback(self):
        from dhruvcoder import agents
        with mock.patch.object(agents.models,'complete',side_effect=Exception('boom')):
            t=time.time(); text,prov=agents.run_agent('planner','task','',1)
            self.assertLess(time.time()-t,5); self.assertEqual(prov,'demo-fallback'); self.assertIn('Plan',text)
    def test_parallel_bounded(self):
        from dhruvcoder import agents
        def slow(*a,**k): time.sleep(2); return 'ok','mock'
        with mock.patch.object(agents.models,'complete',side_effect=slow), \
             mock.patch.object(agents,'propose_patch',return_value={'id':1,'diff':'','path':'main.py'}), \
             mock.patch.object(agents.db,'execute',return_value=1), \
             mock.patch.object(agents.db,'audit',return_value=None):
            t=time.time(); d=agents.orchestrate(1,'task'); dt=time.time()-t
            self.assertEqual(len(d['steps']),6); self.assertLess(dt,5)  # parallel, not 12s
if __name__=='__main__': unittest.main()

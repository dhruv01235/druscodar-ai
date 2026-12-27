import pathlib, re, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
CSS = (ROOT / "static" / "style.css").read_text()
HTML = (ROOT / "static" / "index.html").read_text()

class IdeLayout(unittest.TestCase):
    def test_ide_full_width_not_capped(self):
        # IDE section 1240px cap se bahar, poori screen bharta hai
        self.assertIn("#ide{max-width:none", CSS)

    def test_agent_panel_not_thin_strip(self):
        # right panel kam se kam 440px, pehle 350px ki patli patti thi
        m = re.search(r"\.ide\{grid-template-columns:([^;]+);", CSS.split("IDE layout balance")[1])
        self.assertIsNotNone(m)
        cols = m.group(1)
        self.assertIn("minmax(440px", cols)
        self.assertNotIn("350px", cols)

    def test_panels_same_height_own_scroll(self):
        block = CSS.split("IDE layout balance")[1]
        self.assertIn("height:calc(100dvh - 92px)", block)
        self.assertIn(".ide>aside{overflow-y:auto", block)
        self.assertIn(".ide>main{display:flex;flex-direction:column", block)

    def test_editor_and_preview_fill_space(self):
        block = CSS.split("IDE layout balance")[1]
        self.assertIn(".CodeMirror{flex:1 1 auto", block)
        self.assertIn("#previewframe{flex:1 1 auto", block)
        # preview iframe ki fixed 460px height hati, flex se bharta hai
        self.assertNotIn("height:460px", HTML)

    def test_small_screens_stack(self):
        block = CSS.split("IDE layout balance")[1]
        self.assertIn("@media(max-width:1180px)", block)
        self.assertIn("grid-column:1/-1", block)  # agent panel poori chaudai
        self.assertIn("@media(max-width:800px)", block)

    def test_empty_states(self):
        self.assertIn("#diff:empty::after", CSS)
        self.assertIn("#files:empty::after", CSS)

if __name__ == "__main__":
    unittest.main()

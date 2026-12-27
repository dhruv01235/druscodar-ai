import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "static/index.html").read_text()
JS = (ROOT / "static/app.js").read_text()
CSS = (ROOT / "static/style.css").read_text()


class EyeToggle(unittest.TestCase):
    def test_password_eye_button(self):
        self.assertIn('id="showpw" class="eyebtn"', HTML)
        self.assertIn('data-act="toggleSecret" data-arg="password"', HTML)
        self.assertIn('aria-label="Password dikhao"', HTML)
        self.assertIn('aria-pressed="false"', HTML)
        # form submit na ho isliye type=button
        self.assertIn('<button type="button" id="showpw"', HTML)
        # purana checkbox gaya
        self.assertNotIn('type="checkbox" id="showpw"', HTML)

    def test_apikey_eye_button(self):
        self.assertIn('id="showapikey" class="eyebtn"', HTML)
        self.assertIn('data-act="toggleSecret" data-arg="apikey"', HTML)
        self.assertIn('aria-label="API key dikhao"', HTML)

    def test_toggle_logic_and_icons(self):
        self.assertIn("function toggleSecret(id,btn,name)", JS)
        self.assertIn("f.type=shown?'text':'password'", JS)
        self.assertIn("chhupao", JS)
        self.assertEqual(HTML.count('class="eyeon"'), 2)
        self.assertEqual(HTML.count('class="eyeoff"'), 2)

    def test_css_keeps_text_clear_of_icon(self):
        self.assertIn(".pwfield{position:relative", CSS)
        self.assertIn("padding-right:48px", CSS)
        self.assertIn(".eyebtn{position:absolute;right:6px", CSS)


if __name__ == "__main__":
    unittest.main()


class LoginBoxHiddenWhenLoggedIn(unittest.TestCase):
    def test_authbox_hidden_on_login(self):
        self.assertIn("box.hidden=on", JS)
        self.assertIn("classList.toggle('loggedin',on)", JS)
        self.assertIn("html.loggedin #authbox{display:none}", CSS)
        # page load par jhalak na dikhe: head mein token check
        self.assertIn("dc_csrf=", HTML); self.assertNotIn("dc_token", HTML)
        self.assertIn("classList.add('loggedin')", HTML)

    def test_cta_goes_to_ide_when_logged_in(self):
        self.assertIn("if(token){show('ide');return}", JS)

    def test_no_password_dikhao_text_below_field(self):
        self.assertNotIn("> Password dikhao</label>", HTML)

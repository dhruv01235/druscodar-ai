"""SEO + GEO: title/meta/canonical/OG/Twitter/schema/robots/sitemap/llms."""
import json, os, re, sys, tempfile, threading, unittest
import urllib.error, urllib.request
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "s.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import db
from dhruvcoder.server import Handler
from http.server import ThreadingHTTPServer
db.init_db()
srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()


def get(path):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=15) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


class SeoGeo(unittest.TestCase):
    def test_home_head(self):
        code, html = get("/")
        self.assertEqual(code, 200)
        self.assertIn("<title>Druscodar AI", html)
        for needle in ('name="description"', 'name="keywords"',
                       'rel="canonical" href="https://druscodar-ai.vercel.app/"',
                       'property="og:title"', 'property="og:image" content="https://',
                       'name="twitter:card" content="summary_large_image"',
                       'alt="Druscodar AI logo"', "<h1>", "Druscodar AI kya hai?"):
            self.assertIn(needle, html, needle)

    def test_structured_data_valid(self):
        _, html = get("/")
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>',
                            html, re.S)
        self.assertTrue(blocks)
        graph = json.loads(blocks[0])["@graph"]
        types = {x["@type"] for x in graph}
        self.assertTrue({"Organization", "WebSite", "SoftwareApplication",
                         "FAQPage"} <= types, types)
        app = [x for x in graph if x["@type"] == "SoftwareApplication"][0]
        prices = {o["price"] for o in app["offers"]}
        self.assertTrue({"0", "149", "399", "1199"} <= prices, prices)

    def test_about_faq_pages(self):
        for path, needle in (("/about", "About Druscodar AI"),
                             ("/faq", "Druscodar AI ka daam kitna hai?")):
            code, html = get(path)
            self.assertEqual(code, 200, path)
            self.assertIn(needle, html)
            self.assertIn('rel="canonical"', html)
            self.assertIn("Agra", html)

    def test_robots_sitemap_llms(self):
        code, robots = get("/robots.txt")
        self.assertEqual(code, 200)
        self.assertIn("Sitemap: https://druscodar-ai.vercel.app/sitemap.xml", robots)
        self.assertIn("GPTBot", robots)
        self.assertIn("Disallow: /api/", robots)
        code, sm = get("/sitemap.xml")
        self.assertEqual(code, 200)
        for u in ("/about", "/faq", "/support", "/terms"):
            self.assertIn(f"https://druscodar-ai.vercel.app{u}", sm)
        code, llms = get("/llms.txt")
        self.assertEqual(code, 200)
        self.assertIn("# Druscodar AI", llms)
        self.assertIn("₹149", llms)
        self.assertIn("roz 5 project", llms)


if __name__ == "__main__":
    unittest.main()

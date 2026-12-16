import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import db
from dhruvcoder.server import Handler
db.init_db()
class handler(Handler):
    pass

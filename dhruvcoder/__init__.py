import sys as _sys
# __pycache__ project folder mein kabhi na bane (risk-check trigger).
# Package import hote hi bytecode likhna band, taaki tests/tools/app
# koi bhi raasta ho, folder mein .pyc binary files na banein.
_sys.dont_write_bytecode = True

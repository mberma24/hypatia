# Minimal stand-in for the `imp` module, which was removed in Python 3.12.
# ns-3.31 ships waf 2.0.18, which only needs imp.new_module and imp.get_tag.
import sys
import types


def new_module(name):
    return types.ModuleType(name)


def get_tag():
    return sys.implementation.cache_tag

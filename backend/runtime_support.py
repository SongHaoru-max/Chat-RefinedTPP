"""Interpreter policy; dependency availability is checked by installation and doctor."""
MINIMUM_PYTHON=(3,12)

def supported_version(version):
    return tuple(version[:2])>=MINIMUM_PYTHON

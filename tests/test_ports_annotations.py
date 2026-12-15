"""The ports' annotations name types that exist.

Under Python 3.11 to 3.13, the Python of a cloud session where shape light runs the resolver (ADR 0005), annotations
are evaluated when the class is created: a type that no longer exists stops `runwright` from starting. Python 3.14 and
later defer them, so only resolving them by hand shows the fault.
"""

import inspect
import typing
import unittest

from runwright.ports import code_host, event_store, orchestrator


class PortsAnnotationsTest(unittest.TestCase):
    def test_every_port_method_annotation_resolves(self):
        for module in (code_host, event_store, orchestrator):
            for name, port in inspect.getmembers(module, inspect.isclass):
                if port.__module__ != module.__name__:
                    continue
                for method_name, method in inspect.getmembers(port, inspect.isfunction):
                    with self.subTest(port=f"{module.__name__}.{name}.{method_name}"):
                        typing.get_type_hints(method, vars(module))


if __name__ == "__main__":
    unittest.main()

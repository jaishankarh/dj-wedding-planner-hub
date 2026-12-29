"""Builds the app faster in tests: remembers FastAPI's analysis of each route's parameters.

Almost every test builds its own app (`create_app`), and FastAPI works out the parameters of all
of its routes each time: once when a route is declared, and again when its router is first asked for
a request. That was most of the suite's time. The answer depends only on the code, so it is kept:

- for a parameter with a plain default (or none), by its name, annotation, default and whether it
  is in the path;
- for a whole endpoint, on the endpoint itself, so the second pass reuses the first.

Nothing else is shared: every test still gets its own app, endpoints, database and providers.
These are FastAPI's private functions. If an upgrade moves them, `test_fast_routes.py` fails.
"""

import inspect

from fastapi import routing
from fastapi.dependencies import utils

analyze_param = utils.analyze_param
build_dependant = routing._build_dependant_with_parameterless_dependencies

_PLAIN = (str, int, float, bool, type(None))
_params: dict = {}


def _analyze_param(*, param_name, annotation, value, path_param_names):
    def fresh():
        return analyze_param(param_name=param_name, annotation=annotation, value=value, path_param_names=path_param_names)

    if value is not inspect.Signature.empty and type(value) not in _PLAIN:
        return fresh()  # Depends(...), Body(...): made anew by each router, and may hold its closures
    key = (param_name, annotation, type(value), value, param_name in path_param_names)
    try:
        known = _params.get(key)
    except TypeError:  # an unhashable annotation
        return fresh()
    if known is None:
        known = _params[key] = fresh()
    return known


def _build_dependant(*, path, call, dependencies):
    if dependencies or not inspect.isfunction(call):
        return build_dependant(path=path, call=call, dependencies=dependencies)
    # Kept on the endpoint, so it goes when the test's app goes.
    known = call.__dict__.setdefault("_test_dependants", {})
    if path not in known:
        known[path] = build_dependant(path=path, call=call, dependencies=dependencies)
    return known[path]


def install() -> None:
    utils.analyze_param = _analyze_param
    routing._build_dependant_with_parameterless_dependencies = _build_dependant


def uninstall() -> None:
    utils.analyze_param = analyze_param
    routing._build_dependant_with_parameterless_dependencies = build_dependant

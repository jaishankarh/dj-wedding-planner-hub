"""The suite's faster app building (`fast_routes.py`) changes nothing about the routes."""


import fast_routes
from wedding_api.app import create_app
from staff_harness import client, clock, dev_db, make_client  # noqa: F401


def _shape(dependant) -> tuple:
    def fields(params):
        return [(f.name, f.alias, repr(f.field_info)) for f in params]

    return (
        dependant.path, getattr(dependant.call, "__qualname__", None), dependant.request_param_name, dependant.response_param_name,
        fields(dependant.path_params), fields(dependant.query_params), fields(dependant.header_params),
        fields(dependant.cookie_params), fields(dependant.body_params), [_shape(d) for d in dependant.dependencies],
    )


def _declared(routes):
    """Every API route as its router declared it, through routers included in routers."""
    for route in routes:
        if hasattr(route, "original_router"):
            yield from _declared(route.original_router.routes)
        elif hasattr(route, "dependant"):
            yield route


def _served(routes):
    """Every API route as requests reach it: FastAPI analyses an included router's routes again."""
    for route in routes:
        if hasattr(route, "effective_candidates"):
            yield from _served(route.effective_candidates())
        elif getattr(route, "dependant", None) is not None:
            yield route


def _routes(app) -> list:
    return [
        [(sorted(r.methods), _shape(r.dependant)) for r in walk(app.router.routes)] for walk in (_declared, _served)
    ]


def test_every_route_takes_the_same_parameters_as_without_it(dev_db):
    kept = _routes(create_app())
    again = _routes(create_app())
    fast_routes.uninstall()
    try:
        plain = _routes(create_app())
    finally:
        fast_routes.install()

    assert len(plain[0]) == len(plain[1]) > 200
    assert kept == plain and again == plain


def _endpoints(app) -> set:
    return {id(r.dependant.call) for r in _declared(app.router.routes)}


def test_two_apps_never_share_an_endpoint(dev_db):
    first, second = create_app(), create_app()

    assert _endpoints(first) and not _endpoints(first) & _endpoints(second)


def test_an_endpoint_analysed_once_is_not_analysed_again():
    def endpoint(name: str):
        return name

    built = [fast_routes._build_dependant(path="/x/{name}", call=endpoint, dependencies=[]) for _ in range(2)]
    assert built[0] is built[1]

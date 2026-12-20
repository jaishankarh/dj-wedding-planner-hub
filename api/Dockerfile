# The API image (Spec 0.1, #100): FastAPI on Lambda behind the Lambda Web Adapter.
# One image per commit serves both functions: by default the API (`serve`); the ops
# function overrides the command with `wedding_api.ops_lambda.handler`
# (infra/modules/app). Build context: api/. No secret, credential or seed file is
# baked in: settings come from the function's environment and SSM at cold start.
#
#   docker build -t wedding-api api
#
# Both base images come from public.ecr.aws (no Docker Hub rate limit in CI). Where
# that registry is unreachable, pass other sources, e.g.
#   --build-arg PYTHON_IMAGE=python:3.13-slim-bookworm
#   --build-arg ADAPTER_IMAGE=<any image with an executable /lambda-adapter>
ARG PYTHON_IMAGE=public.ecr.aws/docker/library/python:3.13-slim-bookworm
ARG ADAPTER_IMAGE=public.ecr.aws/awsguru/aws-lambda-adapter:1.1.0

FROM ${ADAPTER_IMAGE} AS adapter

FROM ${PYTHON_IMAGE} AS build
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /build
# Dependencies first, so a code-only change reuses this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM ${PYTHON_IMAGE}
# The runtime installs nothing: drop pip, whose vendored libraries (urllib3, msgpack,
# setuptools) the image scan reports (#154).
RUN python -m pip uninstall --yes --quiet pip
COPY --from=adapter /lambda-adapter /opt/extensions/lambda-adapter
COPY --from=build /opt/venv /opt/venv
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
# The adapter: the app listens on 8080; ready once the port accepts connections (the
# API's /api/health answers 503 while the database is down, which must not block a
# cold start). AWS_LWA_ERROR_STATUS_CODES=500 is set on the ops function only
# (infra/modules/app): here it would turn every API 500 into a CloudFront 502.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AWS_LWA_PORT=8080 \
    AWS_LWA_READINESS_CHECK_PROTOCOL=tcp
USER nobody
EXPOSE 8080
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["serve"]

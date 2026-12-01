# The judges' version of the app: shipped schemas and recorded agent runs only.
#
#   docker build -t format-necromancer .
#   docker run --rm -p 8080:8080 --read-only --tmpfs /tmp \
#       -e NECRO_ALLOWED_HOSTS=judges.example.org format-necromancer
#
# .github/workflows/checks.yml builds this image, runs it as above and probes it with
# tools/smoke_judge.py. Uploads, pasted schemas and new judgements are refused by the
# server in this mode. NECRO_EMBED_ORIGIN names one https origin allowed to frame it.
# Schemas that ship with the project still run as generated code, under the time and
# memory limits, which are not a security sandbox: keep the container unprivileged.

FROM python:3.13-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends default-jre-headless curl unzip \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/necro/.tools
RUN curl -fsSLo ksc.zip https://github.com/kaitai-io/kaitai_struct_compiler/releases/download/0.11/kaitai-struct-compiler-0.11.zip \
 && echo "ff89389d9dc9e770d78a24af328763cb1f8e7b31ce7766c9edf10669a060f2a2  ksc.zip" | sha256sum -c - \
 && unzip -q ksc.zip && rm ksc.zip \
 && pip download --no-deps --only-binary=:all: --dest . kaitaistruct==0.11 \
 && echo "5c6ce79177b4e193a577ecd359e26516d1d6d000a0bffd6e1010f2a46a62a561  kaitaistruct-0.11-py2.py3-none-any.whl" | sha256sum -c -

WORKDIR /opt/necro
COPY necro necro
COPY app app
COPY demo/build.py demo/template.html demo/
COPY tests/fixtures tests/fixtures
COPY runs runs
COPY serve.py LICENSE README.md ./

# The overview page is built from real gate runs on the invented RLQ format.
RUN python demo/build.py && find /opt/necro -name __pycache__ -prune -exec rm -rf {} +

RUN useradd --system --no-create-home necro
USER necro
ENV PYTHONDONTWRITEBYTECODE=1 NECRO_ALLOWED_HOSTS=""
EXPOSE 8080
# RENDER_EXTERNAL_HOSTNAME is set by Render to the service's public name; elsewhere it is empty.
CMD ["sh", "-c", "exec python serve.py --judge --host 0.0.0.0 --port 8080 --no-browser --allowed-host \"${NECRO_ALLOWED_HOSTS},${RENDER_EXTERNAL_HOSTNAME}\""]

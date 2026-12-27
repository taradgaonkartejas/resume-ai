# Backend image — worker/scheduler/api (PART-04 compose entries).
# environment.yaml remains the ONE dependency truth; micromamba consumes it
# verbatim so a pinned version can't drift between host and container.
FROM mambaorg/micromamba:2.3.3

COPY --chown=$MAMBA_USER:$MAMBA_USER environment.yaml /tmp/env.yaml
RUN micromamba install -y -n base -f /tmp/env.yaml && micromamba clean --all --yes

WORKDIR /code
COPY --chown=$MAMBA_USER:$MAMBA_USER . /code

# Model fetch stays a setup step (`make fetch-models`), never a boot-time
# surprise: hashed embeddings cover the worker until MiniLM is present.
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["micromamba", "run", "-n", "base"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
